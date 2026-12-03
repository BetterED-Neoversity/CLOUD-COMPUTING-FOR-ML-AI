"""Cost of homework 3 from metrics and metadata, not from the bill (homework 3, step 8).

    python3 scripts/cost.py gather --endpoint tlc-eta --front tlc-eta-front --hours 48 --out evidence/cost_inputs.json
    python3 scripts/cost.py report --inputs evidence/cost_inputs.json --realtime evidence/realtime.json

The bill comes a day late and mixes everything; the metrics say what this service used:

    serverless   compute = sum of ModelLatency (seconds) x price per second of the memory size
                 (an approximation of the billed processing time; in the course account students have
                 no access to billing, so the estimate is checked with the price list, not with the bill)
                 + data in and out x $0.016 per GB
    real-time    instance-hours x $0.056 (ml.t2.medium) x instances, from creation to deletion;
                 $ per 1000 of the comparison = that cost / answered requests of compare/replay_day.py
    Lambda       billed GB-seconds from the platform.report records of the front's JSON log + requests
    logs         ingested GB x $0.50 (5 GB a month are free per account)

Prices: us-east-1 price list; check the current price in the AWS Pricing Calculator (https://calculator.aws/).
"""
import argparse
import datetime as dt
import json
from pathlib import Path

PRICE = {
    "serverless_per_gb_second": 0.00002,  # Mem-1GB 0.00002/s, Mem-2GB 0.00004/s: linear in GB
    "endpoint_data_per_gb": 0.016,  # Hst:Data-Bytes-In and Data-Bytes-Out
    "ml.t2.medium_hour": 0.056,
    "lambda_gb_second": 0.0000166667,
    "lambda_request": 0.0000002,
    "logs_ingest_gb": 0.50,
    "alarm_metric_month": 0.10,
}


def serverless_cost(model_seconds, memory_gb, gb_in=0.0, gb_out=0.0):
    return model_seconds * memory_gb * PRICE["serverless_per_gb_second"] + (gb_in + gb_out) * PRICE["endpoint_data_per_gb"]


def realtime_cost(hours, instances, price=PRICE["ml.t2.medium_hour"]):
    return hours * instances * price


def lambda_cost(gb_seconds, requests):
    return gb_seconds * PRICE["lambda_gb_second"] + requests * PRICE["lambda_request"]


def per_1000(total, predictions):
    return None if not predictions else total / predictions * 1000


def break_even(seconds_per_prediction, memory_gb, price_hour=PRICE["ml.t2.medium_hour"], instances=1):
    """Predictions a day at which one real-time instance costs as much as serverless."""
    per_prediction = seconds_per_prediction * memory_gb * PRICE["serverless_per_gb_second"]
    return price_hour * 24 * instances / per_prediction


def gather(cw, logs, endpoint, front, hours, variant="AllTraffic", poll=2.0):
    import time

    end = dt.datetime.now(dt.timezone.utc)
    start = end - dt.timedelta(hours=hours)

    def total(metric, stat="Sum"):
        dims = [{"Name": "EndpointName", "Value": endpoint}, {"Name": "VariantName", "Value": variant}]
        out = cw.get_metric_statistics(Namespace="AWS/SageMaker", MetricName=metric, Dimensions=dims,
                                       StartTime=start, EndTime=end, Period=3600, Statistics=[stat])
        return sum(p[stat] for p in out["Datapoints"])

    query = ('filter type = "platform.report" | stats sum(record.metrics.billedDurationMs) as billed_ms, '
             'max(record.metrics.memorySizeMB) as memory_mb, count(*) as requests')
    qid = logs.start_query(logGroupName=f"/aws/lambda/{front}", queryString=query,
                           startTime=int(start.timestamp()), endTime=int(end.timestamp()))["queryId"]
    while (result := logs.get_query_results(queryId=qid))["status"] not in {"Complete", "Failed", "Cancelled", "Timeout"}:
        time.sleep(poll)
    row = {f["field"]: float(f["value"]) for f in (result["results"] or [[]])[0]} if result["results"] else {}
    return {"window_hours": hours, "until": end.isoformat(timespec="seconds"),
            "invocations": total("Invocations"),
            "model_latency_seconds": total("ModelLatency") / 1e6,  # microseconds in CloudWatch
            "front_billed_gb_seconds": row.get("billed_ms", 0) / 1000 * row.get("memory_mb", 0) / 1024,
            "front_requests": row.get("requests", 0)}


def realtime_answers(rt_log):
    import csv

    with open(rt_log, encoding="utf-8") as f:
        return sum(1 for r in csv.DictReader(f) if r.get("outcome") == "ok")


def report(inputs, memory_gb=2.0, predictions=None, realtime=None, logs_gb=0.0, rt_answers=None):
    serverless = serverless_cost(inputs["model_latency_seconds"], memory_gb)
    front = lambda_cost(inputs["front_billed_gb_seconds"], inputs["front_requests"])
    rows = [("serverless endpoint (compute)", serverless), ("Lambda front", front),
            ("CloudWatch Logs ingestion (before the free 5 GB)", logs_gb * PRICE["logs_ingest_gb"])]
    if realtime:
        created = dt.datetime.fromisoformat(realtime["created_at"].replace("Z", "+00:00"))
        deleted = dt.datetime.fromisoformat(realtime["deleted_at"].replace("Z", "+00:00"))
        hours = (deleted - created).total_seconds() / 3600
        rt_cost = realtime_cost(hours, 2)
        rows.append((f"real-time {realtime.get('instance_type', 'ml.t2.medium')} x2, {hours:.2f} h", rt_cost))
    total = sum(v for _, v in rows)
    n = predictions or inputs["invocations"]
    seconds_each = inputs["model_latency_seconds"] / inputs["invocations"] if inputs["invocations"] else None
    rt_per_1000 = round(per_1000(rt_cost, rt_answers), 6) if realtime and rt_answers else None
    return {"rows": [(k, round(v, 6)) for k, v in rows], "total": round(total, 6), "predictions": n,
            "realtime_usd_per_1000": rt_per_1000, "realtime_answers": rt_answers,
            "usd_per_1000": None if not n else round(per_1000(serverless + front, n), 6),
            "seconds_per_call": seconds_each,
            "break_even_per_day": None if not seconds_each else round(break_even(seconds_each, memory_gb))}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gather")
    g.add_argument("--endpoint", required=True)
    g.add_argument("--front", required=True)
    g.add_argument("--hours", type=float, default=48)
    g.add_argument("--out", default="evidence/cost_inputs.json")
    r = sub.add_parser("report")
    r.add_argument("--inputs", default="evidence/cost_inputs.json")
    r.add_argument("--memory-gb", type=float, default=2.0)
    r.add_argument("--predictions", type=int, default=None, help="rows of the prediction log; default: Invocations")
    r.add_argument("--realtime", default=None, help="evidence/realtime.json with created_at and deleted_at")
    r.add_argument("--rt-log", default=None, help="evidence/rt_log.csv: answers of the real-time comparison")
    r.add_argument("--logs-gb", type=float, default=0.0)
    a = p.parse_args(argv)
    if a.cmd == "gather":
        import boto3

        data = gather(boto3.client("cloudwatch"), boto3.client("logs"), a.endpoint, a.front, a.hours)
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
        print(json.dumps(data, indent=1))
        return
    realtime = json.loads(Path(a.realtime).read_text(encoding="utf-8")) if a.realtime else None
    rt_answers = realtime_answers(a.rt_log) if a.rt_log else None
    result = report(json.loads(Path(a.inputs).read_text(encoding="utf-8")), a.memory_gb, a.predictions, realtime, a.logs_gb,
                    rt_answers)
    print("| Item | USD (розрахунок) |\n|---|---|")
    for k, v in result["rows"]:
        print(f"| {k} | {v:.6f} |")
    print(f"| **Total** | **{result['total']:.6f}** |\n")
    print(f"$ per 1000 predictions (serverless + front): {result['usd_per_1000']}; "
          f"break-even with one ml.t2.medium: {result['break_even_per_day']} predictions a day")
    if result["realtime_usd_per_1000"] is not None:
        print(f"$ per 1000 on the real-time comparison: {result['realtime_usd_per_1000']} "
              f"({result['realtime_answers']} answers in evidence/rt_log.csv)")


if __name__ == "__main__":
    main()
