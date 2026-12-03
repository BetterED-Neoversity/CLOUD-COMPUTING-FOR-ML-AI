"""Two Logs Insights queries over the validator's log group, saved as evidence/logs-insights.csv.

    python scripts/logs_insights.py [--hours 24]

1. Decisions and reasons: how many files were validated, quarantined, failed, and why.
2. GB-seconds from the platform.report records of the JSON log format, and their price.
"""
import argparse
import csv
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent

QUERIES = {
    # validated, duplicate and failed records have no reason field: grouping by it would drop them,
    # and grouping by error would split the failed records by their tmp path
    "decisions": """filter ispresent(decision)
| fields decision, coalesce(reason, error, "-") as why
| stats count(*) as records, earliest(why) as example by decision
| sort records desc""",
    # billedDurationMs × memorySizeMB / 1024 / 1000 = GB-seconds
    "gb_seconds": """filter type = "platform.report"
| stats count(*) as invocations,
        sum(record.metrics.billedDurationMs) as billed_ms,
        sum(record.metrics.billedDurationMs * record.metrics.memorySizeMB) / 1024 / 1000 as gb_seconds,
        max(record.metrics.maxMemoryUsedMB) as max_memory_used_mb""",
}
# Lambda x86 in us-east-1: $0.0000166667 per GB-second and $0.20 per million requests
PRICE_GB_S = 0.0000166667
PRICE_REQUEST = 0.20 / 1_000_000


def aws(*args):
    done = subprocess.run(["aws", *args, "--output", "json"], capture_output=True, text=True)
    if done.returncode != 0:
        sys.exit(f"aws {args[0]} {args[1]} failed: {done.stderr.strip()}")
    return json.loads(done.stdout)


def run(group, query, hours):
    end = int(time.time())
    qid = aws("logs", "start-query", "--log-group-name", group, "--start-time", str(end - hours * 3600),
              "--end-time", str(end), "--query-string", query)["queryId"]
    while True:
        result = aws("logs", "get-query-results", "--query-id", qid)
        if result["status"] in ("Complete", "Failed", "Cancelled", "Timeout"):
            break
        time.sleep(2)
    if result["status"] != "Complete":
        sys.exit(f"query {result['status']}")
    return [{f["field"]: f["value"] for f in row if f["field"] != "@ptr"} for row in result["results"]]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--out", default=str(HERE / "evidence" / "logs-insights.csv"))
    args = parser.parse_args()
    out = json.loads(subprocess.run(["terraform", f"-chdir={HERE / 'ingest'}", "output", "-json"], check=True,
                                    capture_output=True, text=True).stdout)
    group = out["validator"]["value"]["log_group"]

    lines = []
    for name, query in QUERIES.items():
        for row in run(group, query, args.hours):
            lines.append({"query": name, **row})
    cost = next((r for r in lines if r["query"] == "gb_seconds"), None)
    if cost:
        usd = float(cost["gb_seconds"]) * PRICE_GB_S + float(cost["invocations"]) * PRICE_REQUEST
        lines.append({"query": "cost_usd", "value": f"{usd:.8f}", "note": "calculation from the price list, not a bill line"})
    Path(args.out).parent.mkdir(exist_ok=True)
    fields = sorted({k for r in lines for k in r}, key=lambda k: (k != "query", k))
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(lines)
    for r in lines:
        print(r)


if __name__ == "__main__":
    main()
