"""Switch the replay loader of homework 3 to January 2025 and record the moment (homework 4, step 1).

    python3 scripts/replay_jan.py --parameter /tlc/eta/replay-start --start 2025-01-03 --schedule evidence/replay_schedule.json

It sets the Parameter Store value ReplayStart that the replay loader of Topic 6 reads, and
appends {"replay_start", "set_at"} to replay_schedule.json: scripts/exclusions.py maps replay
days to real time from this file. Normally the EventBridge Scheduler of homework 3 does the
switch on the first day of week 4; run this only if it did not, or with --start 2025-01-04 if
you start after the second day of the week.
"""
import argparse
import datetime as dt
import json
from pathlib import Path


def switch(ssm, parameter, start, schedule_path, now=None):
    dt.date.fromisoformat(start)
    now = now or dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    ssm.put_parameter(Name=parameter, Value=start, Type="String", Overwrite=True)
    path = Path(schedule_path)
    schedule = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    schedule.append({"replay_start": start, "set_at": now.isoformat().replace("+00:00", "Z")})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(schedule, indent=1) + "\n", encoding="utf-8")
    return schedule


def main(argv=None, ssm=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--parameter", required=True)
    p.add_argument("--start", default="2025-01-03")
    p.add_argument("--schedule", default="evidence/replay_schedule.json")
    a = p.parse_args(argv)
    if ssm is None:
        import boto3

        ssm = boto3.client("ssm")
    schedule = switch(ssm, a.parameter, a.start, a.schedule)
    print(f"ReplayStart = {a.start}; {len(schedule)} entries in {a.schedule}")


if __name__ == "__main__":
    main()
