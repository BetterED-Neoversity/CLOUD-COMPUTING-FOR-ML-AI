"""What the Topic 3 lab leaves besides the stack ingest, which lives until the final project.

    python scripts/leftovers.py [--wait 70]

Every line ends with «ok» or «CHECK». The stack itself (queue, function, topic,
alarm, workgroup, tables) is not a leftover: Topics 4-10 use it. With --wait the
queue counts are polled for up to that many seconds: a purge takes up to 60 s,
and the approximate counts of SQS lag behind it.
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


def aws(*args):
    done = subprocess.run(["aws", *args, "--output", "json"], capture_output=True, text=True)
    if done.returncode != 0:
        # a denied or expired call must not print «0 — ok»
        sys.exit(f"cannot read ({args[0]} {args[1]}): {done.stderr.strip()} — AccessDenied or an expired login (aws login --profile course-login, or aws login in your own account)?")
    return json.loads(done.stdout) if done.stdout.strip() else None


def count(bucket, prefix):
    # list-objects-v2 of the AWS CLI never prints KeyCount: count Contents
    return aws("s3api", "list-objects-v2", "--bucket", bucket, "--prefix", prefix,
               "--query", "length(Contents || `[]`)") or 0


def messages(url):
    attrs = (aws("sqs", "get-queue-attributes", "--queue-url", url, "--attribute-names",
                 "ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible") or {}).get("Attributes", {})
    return sum(int(v) for v in attrs.values())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--wait", type=int, default=0, help="poll the queue counts for up to this many seconds")
    args = parser.parse_args()
    out = json.loads(subprocess.run(["terraform", f"-chdir={HERE / 'ingest'}", "output", "-json"], check=True,
                                    capture_output=True, text=True).stdout)
    bucket = out["data_bucket"]["value"]
    queue = out["queue"]["value"]

    poison = count(bucket, "raw/poison/")
    print(f"objects in raw/poison/: {poison} — {'ok' if poison == 0 else 'CHECK: make clean-lab'}")

    deadline = time.monotonic() + args.wait
    for label, url in (("queue", queue["url"]), ("dlq", queue["dlq_url"])):
        n = messages(url)
        while n and time.monotonic() < deadline:
            time.sleep(10)
            n = messages(url)
        print(f"messages in {label}: {n} — {'ok' if n == 0 else 'CHECK: wait a minute, then make leftovers'}")

    csv = count(bucket, "reports/csv/green/")
    print(f"objects in reports/csv/green/: {csv} — info: the CSV copy is needed only for make report; "
          f"remove with aws s3 rm s3://{bucket}/reports/csv/green/ --recursive")
    versions = (aws("s3api", "list-objects-v2", "--bucket", bucket, "--prefix", "curated/green/", "--delimiter", "/",
                    "--query", "CommonPrefixes[].Prefix") or [])
    print(f"curated versions: {len(versions)} — info: keep every version a manifest in curated/manifests/ names")

    group = out["validator"]["value"]["log_group"]
    days = aws("logs", "describe-log-groups", "--log-group-name-prefix", group, "--query", "logGroups[0].retentionInDays")
    print(f"retention of {group}: {days} days — {'ok' if days else 'CHECK: the group has no retention'}")


if __name__ == "__main__":
    main()
