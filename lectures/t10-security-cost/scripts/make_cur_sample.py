"""Write a synthetic CUR 2.0 sample of the course system (Parquet) for the backup path.

    python scripts/make_cur_sample.py [--out data/cur-sample.parquet]

The columns are exactly those that the export of core selects (Topic 2, core/cur.tf), so the
same SQL runs on this sample in DuckDB and on the real export in Athena. Every number here is
SYNTHETIC: the usage amounts and rates only make the sample look like a bill of five weeks.
Do not quote them as prices; the real sample is cut from the export after a run.
"""
import argparse
import os
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import duckdb

ACCOUNT = "111122223333"
START = date(2026, 10, 5)  # week 1 of the course
DAYS = 35                  # five weeks
SEED = 10

# component, product code, usage type, operation, resource, pricing unit, synthetic rate per unit,
# (usage per day low, high), first day of use (week of the course), tagged
LINES = [
    ("core", "AmazonS3", "TimedStorage-ByteHrs", "StandardStorage", "tlc-data-student-12345", "GB-Mo", 0.023, (0.03, 0.05), 0, True),
    ("core", "AmazonECR", "TimedStorage-ByteHrs", "", "tlc-prep", "GB-Mo", 0.10, (0.009, 0.01), 7, True),
    ("ingest", "AWSLambda", "Lambda-GB-Second", "Invoke", "tlc-validator", "Lambda-GB-Second", 0.0000166667, (0, 400), 14, True),
    ("ingest", "AmazonAthena", "DataScannedInTB", "", "tlc-lake", "Terabytes", 5.0, (0, 0.00002), 14, True),
    ("train", "AmazonSageMaker", "Train-Spot:ml.m5.large", "RunInstance", "tlc-train-job", "Hrs", 0.035, (0, 0.6), 14, True),
    ("train", "AmazonSageMaker", "Processing:ml.t3.medium", "RunInstance", "tlc-features-job", "Hrs", 0.05, (0, 0.4), 14, True),
    ("registry", "AmazonSageMaker", "MLflowApp-Hrs", "", "tlc-mlflow", "Hrs", 0.0, (0, 1), 21, True),
    ("serve", "AmazonSageMaker", "ServerlessInf:Mem-2GB", "", "tlc-eta", "Second", 0.00004, (0, 2000), 21, True),
    ("pipeline", "AmazonSageMaker", "Train-Spot:ml.m5.large", "RunInstance", "tlc-eta-train", "Hrs", 0.035, (0, 0.5), 28, True),
    ("observe", "AmazonCloudWatch", "CW:MetricMonitorUsage", "MetricStorage", "tlc-eta", "Metrics", 0.01, (0, 2), 28, True),
    ("rag", "AmazonBedrock", "NovaMicro-input-tokens", "InvokeModel", "tlc-rag-profile", "1K tokens", 0.000035, (0, 300), 28, True),
    ("rag", "AmazonBedrock", "NovaMicro-output-tokens", "InvokeModel", "tlc-rag-profile", "1K tokens", 0.00014, (0, 80), 28, True),
    ("govern", "AmazonBedrock", "Guardrail-ContentPolicyUnitsConsumed", "ApplyGuardrail", "tlc-rag-guardrail", "TextUnit", 0.00015, (0, 40), 32, True),
    ("govern", "AWSCloudTrail", "DataEventsRecorded", "", "tlc-data-events", "Events", 0.000001, (0, 300), 32, True),
    # outside the rule: the manual steps of Topic 1 before the tags, and services without tags
    (None, "AmazonEC2", "BoxUsage:t3.micro", "RunInstances", "i-0example0topic1", "Hrs", 0.0104, (0, 2), 0, False),
    (None, "AWSDataTransfer", "DataTransfer-Out-Bytes", "", "", "GB", 0.09, (0, 0.01), 0, False),
]


def build(rng):
    rows = []
    for day in range(DAYS):
        start = datetime.combine(START + timedelta(days=day), datetime.min.time(), tzinfo=timezone.utc)
        end = start + timedelta(days=1)
        for n, (component, product, usage_type, operation, resource, unit, rate, (low, high), first, tagged) in enumerate(LINES):
            if day < first:
                continue
            amount = round(rng.uniform(low, high), 6)
            if amount == 0:
                continue
            tags = {"user_course": "cloud-ml", "user_component": component, "user_owner": "student"} if tagged else {}
            rows.append({
                "identity_line_item_id": f"sample-{day:02d}-{n:02d}",
                "identity_time_interval": f"{start:%Y-%m-%dT%H:%M:%SZ}/{end:%Y-%m-%dT%H:%M:%SZ}",
                "bill_billing_period_start_date": start.replace(day=1),
                "line_item_usage_account_id": ACCOUNT,
                "line_item_line_item_type": "Usage",
                "line_item_usage_start_date": start,
                "line_item_usage_end_date": end,
                "line_item_product_code": product,
                "line_item_usage_type": f"USE1-{usage_type}",
                "line_item_operation": operation,
                "line_item_resource_id": resource,
                "line_item_usage_amount": amount,
                "line_item_unblended_cost": round(amount * rate, 10),
                "line_item_net_unblended_cost": round(amount * rate, 10),
                "line_item_currency_code": "USD",
                "product_region_code": "us-east-1",
                "pricing_unit": unit,
                "tag_keys": list(tags),
                "tag_values": list(tags.values()),
                "sample_kind": "synthetic",
            })
    return rows


def write(path, seed=SEED):
    import pandas as pd
    frame = pd.DataFrame(build(random.Random(seed)))  # noqa: F841 (read by DuckDB below)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    duckdb.sql(f"""
        COPY (
          SELECT * EXCLUDE (tag_keys, tag_values), map(tag_keys, tag_values) AS resource_tags
          FROM frame
        ) TO '{path}' (FORMAT parquet)
    """)
    return len(frame)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "data" / "cur-sample.parquet"))
    args = parser.parse_args(argv)
    print(f"{write(args.out)} synthetic line items → {os.path.relpath(args.out)}")


if __name__ == "__main__":
    main()
