"""Replay loader: every 5 minutes, the TLC trips of one replay day go to the front.

Entry point of the function name("eta-replay") on the image target lambda of tlc-prep
(image_config.command = ["tlc_prep.replay.handler"]), started by EventBridge Scheduler with
{"scheduled_time": "<aws.scheduler.scheduled-time>"}.

The rule, the same for homework 3, Topic 6, homework 4 and Topic 8:

    replay day = ReplayStart + whole real days since ReplayStart was set (LastModifiedDate)
    trips sent = pickup time of day in [t - 5 min, t), t = the scheduled UTC time of day

so one replay day lasts one real day and is sent exactly once, in the daily shape of real
traffic. Day files: s3://<DATA_BUCKET>/<REPLAY_PREFIX><YYYY-MM-DD>.jsonl.gz (make replay-data).
The call goes through the Function URL, signed with SigV4 like any other client.

Environment: REPLAY_PARAMETER, DATA_BUCKET, REPLAY_PREFIX, FRONT_URL, WINDOW_MINUTES, BATCH_SIZE.
"""
import datetime as dt
import gzip
import json
import logging
import os
import urllib.error
import urllib.request

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def parse_time(text):
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(dt.timezone.utc)


def replay_day(replay_start, set_at, moment):
    """The TLC day replayed at `moment`, or None before the parameter was set."""
    if moment < set_at:
        return None
    return replay_start + dt.timedelta(days=(moment - set_at) // dt.timedelta(days=1))


def window(scheduled, minutes):
    """(replay moment, start minute of day, end minute of day) of the window that ends at `scheduled`."""
    scheduled = scheduled.replace(second=0, microsecond=0)
    start = scheduled - dt.timedelta(minutes=minutes)
    first = start.hour * 60 + start.minute
    return start, first, first + minutes


def minute_of_day(pickup):
    # "2024-12-24T08:05:00" or "2024-12-24 08:05:00": the TLC local time, taken as is
    return int(pickup[11:13]) * 60 + int(pickup[14:16])


def select(trips, first, last):
    return [t for t in trips if first <= minute_of_day(t["pickup_datetime"]) < last]


def batches(items, size):
    for i in range(0, len(items), size):
        yield items[i:i + size]


class Replay:
    def __init__(self, ssm, s3, post, env=None, cache_dir="/tmp"):
        env = env or os.environ
        self.ssm, self.s3, self.post = ssm, s3, post
        self.parameter = env["REPLAY_PARAMETER"]
        self.bucket = env["DATA_BUCKET"]
        self.prefix = env.get("REPLAY_PREFIX", "features/replay/green/")
        self.url = env["FRONT_URL"]
        self.minutes = int(env.get("WINDOW_MINUTES", "5"))
        self.batch = int(env.get("BATCH_SIZE", "500"))
        self.cache_dir = cache_dir

    def day_file(self, day):
        """Trips of one TLC day; the warm execution environment keeps the file in /tmp."""
        key = f"{self.prefix}{day.isoformat()}.jsonl.gz"
        local = os.path.join(self.cache_dir, f"replay-{day.isoformat()}.jsonl.gz")
        if not os.path.exists(local):
            body = self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()
            with open(local, "wb") as f:
                f.write(body)
        with gzip.open(local, "rt", encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def run(self, scheduled):
        parameter = self.ssm.get_parameter(Name=self.parameter)["Parameter"]
        replay_start = dt.date.fromisoformat(parameter["Value"])
        set_at = parameter["LastModifiedDate"]
        set_at = set_at if set_at.tzinfo else set_at.replace(tzinfo=dt.timezone.utc)
        moment, first, last = window(scheduled, self.minutes)
        day = replay_day(replay_start, set_at, moment)
        result = {"replay_start": replay_start.isoformat(), "set_at": set_at.isoformat(),
                  "window": f"{first // 60:02d}:{first % 60:02d}-{last // 60:02d}:{last % 60:02d}",
                  "replay_day": day.isoformat() if day else None, "sent": 0, "statuses": []}
        if day is None:
            logger.info("replay_skipped", extra={**result, "reason": "window starts before ReplayStart was set"})
            return result
        try:
            trips = select(self.day_file(day), first, last)
        except self.s3.exceptions.NoSuchKey:
            logger.warning("replay_skipped", extra={**result, "reason": f"no day file {self.prefix}{day}.jsonl.gz"})
            return result
        for part in batches(trips, self.batch):
            status = self.post(self.url, {"instances": part, "source": "replay"})
            result["statuses"].append(status)
            if status == 200:
                result["sent"] += len(part)
        logger.info("replay_window", extra={**result, "trips": len(trips)})
        return result


def signed_post(url, payload, session=None, timeout=60):
    """POST JSON to a Function URL with AuthType AWS_IAM: SigV4, service lambda."""
    import boto3
    from botocore.auth import SigV4Auth
    from botocore.awsrequest import AWSRequest

    session = session or boto3.Session()
    body = json.dumps(payload).encode()
    request = AWSRequest(method="POST", url=url, data=body, headers={"Content-Type": "application/json"})
    SigV4Auth(session.get_credentials().get_frozen_credentials(), "lambda", session.region_name).add_auth(request)
    http = urllib.request.Request(url, data=body, headers=dict(request.headers.items()), method="POST")
    try:
        with urllib.request.urlopen(http, timeout=timeout) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        logger.warning("front_error", extra={"status": exc.code, "body": exc.read().decode(errors="replace")[:300]})
        return exc.code


def handler(event, context=None):
    import boto3  # in the Lambda base image

    scheduled = parse_time(event["scheduled_time"]) if event.get("scheduled_time") else dt.datetime.now(dt.timezone.utc)
    return Replay(boto3.client("ssm"), boto3.client("s3"), signed_post).run(scheduled)
