"""evidence/replay_schedule.json from the history of the parameter ReplayStart (homework 3, step 2; Topic 8 reads it).

    python3 scripts/replay_schedule.py --parameter /tlc/eta/replay-start

Every value the parameter ever had, with the moment it was set (GetParameterHistory, oldest first):
`make replay-on`, the January switch of the schedule and a manual `make replay-jan` of Topic 8 alike.
"""
import argparse
import datetime as dt
import json
from pathlib import Path


def history(ssm, parameter):
    entries, token = [], None
    while True:
        page = ssm.get_parameter_history(Name=parameter, **({"NextToken": token} if token else {}))
        entries += page["Parameters"]
        token = page.get("NextToken")
        if not token:
            break
    out = []
    for e in sorted(entries, key=lambda e: e["LastModifiedDate"]):
        when = e["LastModifiedDate"]
        when = (when if when.tzinfo else when.replace(tzinfo=dt.timezone.utc)).astimezone(dt.timezone.utc)
        out.append({"replay_start": e["Value"], "set_at": when.replace(microsecond=0).isoformat().replace("+00:00", "Z")})
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--parameter", required=True)
    p.add_argument("--out", default="evidence/replay_schedule.json")
    a = p.parse_args(argv)
    import boto3

    schedule = history(boto3.client("ssm"), a.parameter)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(schedule, indent=1) + "\n", encoding="utf-8")
    for s in schedule:
        print(f"ReplayStart = {s['replay_start']} since {s['set_at']}")


if __name__ == "__main__":
    main()
