"""Metrics of the endpoint for the evidence: CSV and one chart (homework 3, step 6).

    python3 scripts/metrics.py --endpoint tlc-eta --hours 3 --csv evidence/cloudwatch_metrics.csv --png evidence/cloudwatch_metrics.png

GetMetricData, one-minute points: Invocations, Invocation5XXErrors, Invocation4XXErrors (Sum),
ModelLatency and OverheadLatency (p50, p95; microseconds in CloudWatch, milliseconds in the CSV),
ModelSetupTime (Maximum, cold starts of serverless) and ServerlessConcurrentExecutionsUtilization
(Maximum). Points of one minute are kept for 15 days, so export after the test, not weeks later.
"""
import argparse
import csv
import datetime as dt
from pathlib import Path

QUERIES = [
    ("invocations", "Invocations", "Sum", 1),
    ("errors_5xx", "Invocation5XXErrors", "Sum", 1),
    ("errors_4xx", "Invocation4XXErrors", "Sum", 1),
    ("model_latency_p50_ms", "ModelLatency", "p50", 0.001),
    ("model_latency_p95_ms", "ModelLatency", "p95", 0.001),
    ("overhead_latency_p95_ms", "OverheadLatency", "p95", 0.001),
    ("model_setup_time_max_ms", "ModelSetupTime", "Maximum", 0.001),
    ("concurrency_utilization_max", "ServerlessConcurrentExecutionsUtilization", "Maximum", 1),
]


def fetch(cw, endpoint, variant, start, end, period=60):
    queries = [{"Id": f"m{i}", "Label": label, "ReturnData": True,
                "MetricStat": {"Metric": {"Namespace": "AWS/SageMaker", "MetricName": metric,
                                          "Dimensions": [{"Name": "EndpointName", "Value": endpoint},
                                                         {"Name": "VariantName", "Value": variant}]},
                               "Period": period, "Stat": stat}}
               for i, (label, metric, stat, _) in enumerate(QUERIES)]
    scale = {label: k for label, _, _, k in QUERIES}
    table, token = {}, None
    while True:
        page = cw.get_metric_data(MetricDataQueries=queries, StartTime=start, EndTime=end,
                                  **({"NextToken": token} if token else {}))
        for result in page["MetricDataResults"]:
            for t, v in zip(result["Timestamps"], result["Values"]):
                table.setdefault(t, {})[result["Label"]] = round(v * scale[result["Label"]], 3)
        token = page.get("NextToken")
        if not token:
            break
    return [{"time": t.isoformat(), **table[t]} for t in sorted(table)]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--endpoint", required=True)
    p.add_argument("--variant", default="AllTraffic")
    p.add_argument("--hours", type=float, default=3)
    p.add_argument("--csv", default="evidence/cloudwatch_metrics.csv")
    p.add_argument("--png", default="evidence/cloudwatch_metrics.png")
    a = p.parse_args(argv)
    import boto3

    end = dt.datetime.now(dt.timezone.utc)
    rows = fetch(boto3.client("cloudwatch"), a.endpoint, a.variant, end - dt.timedelta(hours=a.hours), end)
    Path(a.csv).parent.mkdir(parents=True, exist_ok=True)
    with open(a.csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["time"] + [q[0] for q in QUERIES])
        w.writeheader()
        w.writerows(rows)
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (top, bottom) = plt.subplots(2, 1, figsize=(8, 5), sharex=True)
    times = [dt.datetime.fromisoformat(r["time"]) for r in rows]
    top.bar(times, [r.get("invocations", 0) for r in rows], width=1 / 1440, label="Invocations / min")
    top.legend(fontsize=8)
    for label in ("model_latency_p95_ms", "overhead_latency_p95_ms", "model_setup_time_max_ms"):
        bottom.plot(times, [r.get(label) for r in rows], marker=".", label=label)
    bottom.set_ylabel("ms")
    bottom.legend(fontsize=8)
    fig.suptitle(f"{a.endpoint} / {a.variant}")
    fig.tight_layout()
    fig.savefig(a.png, dpi=150)
    print(f"{len(rows)} points -> {a.csv}, {a.png}")


if __name__ == "__main__":
    main()
