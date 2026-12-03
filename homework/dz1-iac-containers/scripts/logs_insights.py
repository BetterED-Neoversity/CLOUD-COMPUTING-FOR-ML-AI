"""Run the query «Тривалість за кроком» (QUERY below) over /<prefix>/profile
and save the result as evidence/logs-insights.csv.

    python scripts/logs_insights.py [--days 7]
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import time
from pathlib import Path

QUERY = """filter ispresent(duration_s)
| stats avg(duration_s) as avg_s, max(duration_s) as max_s, count(*) as runs by step
| sort max_s desc"""


def aws(*args):
    out = subprocess.run(["aws", *args, "--output", "json"], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--group", default=f"/{os.environ.get('TLC_NAME_PREFIX', 'tlc')}/profile")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--out", default="evidence/logs-insights.csv")
    args = parser.parse_args()

    end = int(time.time())
    query_id = aws("logs", "start-query", "--log-group-name", args.group,
                   "--start-time", str(end - args.days * 86400), "--end-time", str(end),
                   "--query-string", QUERY)["queryId"]
    while True:
        result = aws("logs", "get-query-results", "--query-id", query_id)
        if result["status"] in ("Complete", "Failed", "Cancelled", "Timeout"):
            break
        time.sleep(2)
    if result["status"] != "Complete":
        sys.exit(f"query {result['status']}")

    rows = [{f["field"]: f["value"] for f in row} for row in result["results"]]
    columns = ["step", "avg_s", "max_s", "runs"]
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    stats = result.get("statistics", {})
    print(f"{len(rows)} rows -> {args.out}; scanned {stats.get('bytesScanned', 0):.0f} bytes, "
          f"{stats.get('recordsMatched', 0):.0f} records matched")


if __name__ == "__main__":
    main()
