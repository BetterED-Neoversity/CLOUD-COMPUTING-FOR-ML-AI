"""Token, latency, throttle and cost metrics of the RAG service for the last hours.

    python scripts/metrics.py --hours 3

Reads AWS/Bedrock (InputTokenCount, OutputTokenCount, InvocationLatency, TimeToFirstToken,
InvocationThrottles) for the ModelId of the inference profile, and TLC/RAG CostUSD, the
EMF metric of the API function. Writes evidence/metrics.json.
"""
import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

BEDROCK = [
    ("InputTokenCount", "Sum"), ("OutputTokenCount", "Sum"), ("Invocations", "Sum"),
    ("InvocationThrottles", "Sum"), ("InvocationLatency", "Average"), ("TimeToFirstToken", "Average"),
]


def outputs():
    out = subprocess.run(["terraform", "-chdir=rag", "output", "-json"], check=True, capture_output=True, text=True).stdout
    return {k: v["value"] for k, v in json.loads(out).items()}


def queries(model_id, function_name, period):
    items = []
    for n, (metric, stat) in enumerate(BEDROCK):
        items.append({"Id": f"b{n}", "Label": f"AWS/Bedrock {metric} ({stat})", "MetricStat": {
            "Metric": {"Namespace": "AWS/Bedrock", "MetricName": metric,
                       "Dimensions": [{"Name": "ModelId", "Value": model_id}]},
            "Period": period, "Stat": stat}})
    items.append({"Id": "cost", "Label": "TLC/RAG CostUSD (Sum)", "MetricStat": {
        "Metric": {"Namespace": "TLC/RAG", "MetricName": "CostUSD",
                   "Dimensions": [{"Name": "Function", "Value": function_name}]},
        "Period": period, "Stat": "Sum"}})
    return items


def main(argv=None):
    import boto3

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--hours", type=int, default=3)
    parser.add_argument("--model-id", help="ModelId dimension; default: the ARN of the inference profile")
    parser.add_argument("--out", default="evidence/metrics.json")
    args = parser.parse_args(argv)

    tf = outputs()
    model_id = args.model_id or tf["llm"]["profile_arn"]
    end = dt.datetime.now(dt.timezone.utc)
    start = end - dt.timedelta(hours=args.hours)
    period = args.hours * 3600
    response = boto3.client("cloudwatch").get_metric_data(
        MetricDataQueries=queries(model_id, tf["api"]["function_name"], period), StartTime=start, EndTime=end)
    result = {"model_id": model_id, "from": start.isoformat(), "to": end.isoformat(), "metrics": {}}
    for item in response["MetricDataResults"]:
        result["metrics"][item["Label"]] = item["Values"][0] if item["Values"] else None
        print(f'{item["Label"]:45} {result["metrics"][item["Label"]]}')
    if all(v is None for k, v in result["metrics"].items() if k.startswith("AWS/Bedrock")):
        print("No AWS/Bedrock data for this ModelId: list the dimensions with\n"
              "  aws cloudwatch list-metrics --namespace AWS/Bedrock --metric-name InputTokenCount")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
