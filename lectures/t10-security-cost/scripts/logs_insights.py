"""Guardrail interventions in the model invocation log of Topic 9, exported to CSV.

    python scripts/logs_insights.py [--hours 24]

Reads the invocation log group from the outputs of the rag stack of Topic 9 (in the course account the platform
owns the logging and gives the group). Writes evidence/guardrail-interventions.csv.
Logs Insights charges by scanned data: $0.005 per GB in us-east-1 (Amazon CloudWatch pricing).
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVIDENCE, HERE, aws, rag_output, write_csv  # noqa: E402

QUERY = """fields @timestamp, modelId, identity.arn as caller, operation
| filter ispresent(output.outputBodyJson.amazon-bedrock-guardrailAction) or @message like /GUARDRAIL_INTERVENED|guardrail_intervened|"INTERVENED"/
| sort @timestamp desc
| limit 200"""


def run(log_group, hours, sleep=time.sleep):
    end = int(time.time())
    started = aws("logs", "start-query", "--log-group-name", log_group, "--start-time", str(end - hours * 3600),
                  "--end-time", str(end), "--query-string", QUERY)
    while True:
        result = aws("logs", "get-query-results", "--query-id", started["queryId"])
        if result["status"] in ("Complete", "Failed", "Cancelled", "Timeout"):
            break
        sleep(1)
    rows = [{f["field"]: f["value"] for f in row if not f["field"].startswith("@ptr")} for row in result["results"]]
    return result["status"], rows, result.get("statistics", {})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hours", type=int, default=24)
    args = parser.parse_args(argv)
    status, rows, stats = run(rag_output("observability")["invocation_log_group"], args.hours)
    fields = sorted({k for r in rows for k in r}) or ["@timestamp"]
    write_csv(EVIDENCE / "guardrail-interventions.csv", rows, fields)
    print(f"{status}: {len(rows)} rows, scanned {stats.get('bytesScanned', 0)} bytes "
          f"→ {(EVIDENCE / 'guardrail-interventions.csv').relative_to(HERE)}")


if __name__ == "__main__":
    main()
