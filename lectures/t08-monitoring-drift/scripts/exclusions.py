"""Excluded time ranges of the anomaly detection band: the holidays the replay really reproduced.

    python3 scripts/exclusions.py --schedule evidence/replay_schedule.json --endpoint tlc-eta \
        --variant AllTraffic --out observe/anomaly-detector.json [--now YYYY-MM-DDT10:00:00Z]

The replay maps real time to TLC days: replay day = ReplayStart + the number of whole real
days since ReplayStart was set. replay_schedule.json lists every moment it was set. A holiday
of the TLC calendar (24-26 and 31 December, 1 January) is excluded only if a replay day showed
it, and the range is in real time, the time of the metric points. The output is the input of
`aws cloudwatch put-anomaly-detector --cli-input-json file://observe/anomaly-detector.json`,
which the stack runs after it creates the alarm.
"""
import argparse
import datetime as dt
import json
from pathlib import Path

HOLIDAYS = [dt.date(2024, 12, 24), dt.date(2024, 12, 25), dt.date(2024, 12, 26), dt.date(2024, 12, 31), dt.date(2025, 1, 1)]


def parse_time(text):
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(dt.timezone.utc)


def replayed_days(schedule, now):
    """(TLC day, real start, real end) for every replay day that started before `now`."""
    segments = sorted(({"start": dt.date.fromisoformat(s["replay_start"]), "set_at": parse_time(s["set_at"])} for s in schedule),
                      key=lambda s: s["set_at"])
    days = []
    for i, seg in enumerate(segments):
        until = segments[i + 1]["set_at"] if i + 1 < len(segments) else now
        k = 0
        while seg["set_at"] + dt.timedelta(days=k) < until:
            begin = seg["set_at"] + dt.timedelta(days=k)
            end = min(begin + dt.timedelta(days=1), until)
            days.append((seg["start"] + dt.timedelta(days=k), begin, end))
            k += 1
    return days


def excluded_ranges(schedule, now, holidays=HOLIDAYS):
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    return [{"StartTime": b.strftime(fmt), "EndTime": e.strftime(fmt), "TlcDay": d.isoformat()}
            for d, b, e in replayed_days(schedule, now) if d in holidays]


def detector_input(endpoint, variant, ranges, timezone="UTC"):
    return {
        "SingleMetricAnomalyDetector": {
            "Namespace": "AWS/SageMaker",
            "MetricName": "Invocations",
            "Dimensions": [{"Name": "EndpointName", "Value": endpoint}, {"Name": "VariantName", "Value": variant}],
            "Stat": "Sum",
        },
        "Configuration": {
            "ExcludedTimeRanges": [{"StartTime": r["StartTime"], "EndTime": r["EndTime"]} for r in ranges],
            # replay days follow real UTC time, not the time zone of New York
            "MetricTimezone": timezone,
        },
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--schedule", required=True)
    p.add_argument("--endpoint", required=True)
    p.add_argument("--variant", default="AllTraffic")
    p.add_argument("--now", default="", help="ISO UTC; empty: the current time")
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    now = parse_time(a.now) if a.now else dt.datetime.now(dt.timezone.utc)
    schedule = json.loads(Path(a.schedule).read_text(encoding="utf-8"))
    ranges = excluded_ranges(schedule, now)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(detector_input(a.endpoint, a.variant, ranges), indent=1) + "\n", encoding="utf-8")
    for r in ranges:
        print(f"exclude {r['TlcDay']}: {r['StartTime']} .. {r['EndTime']}")
    if not ranges:
        print("no holiday was replayed: nothing to exclude")


if __name__ == "__main__":
    main()
