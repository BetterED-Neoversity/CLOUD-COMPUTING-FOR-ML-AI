"""Lambda entry point of the image target `lambda`.

The event names the input files and where the report goes, as local paths or
s3:// addresses:

    {"trips": "s3://<bucket>/raw/green_tripdata_2024-12.parquet",
     "zones": "s3://<bucket>/raw/taxi_zone_lookup.csv",
     "out": "s3://<bucket>/reports/profile-green-2024-12.md"}

Topic 3 calls the same image from an S3 notification; here it only has to
start, which the local runtime emulator of the base image proves.
"""
import os
import time
from urllib.parse import urlparse

from tlc_prep.profile import build_report, log

TMP = "/tmp"


def _split(uri):
    parsed = urlparse(uri)
    return parsed.netloc, parsed.path.lstrip("/")


def _fetch(uri, s3):
    if not uri.startswith("s3://"):
        return uri
    bucket, key = _split(uri)
    local = os.path.join(TMP, os.path.basename(key))
    s3.download_file(bucket, key, local)
    return local


def handler(event, context=None):
    s3 = None
    if any(str(event.get(k, "")).startswith("s3://") for k in ("trips", "zones", "out")):
        import boto3  # in the Lambda base image; the processing image does not need it

        s3 = boto3.client("s3")

    trips = _fetch(event["trips"], s3)
    zones = _fetch(event["zones"], s3)
    report, rows = build_report(trips, zones)

    t = time.monotonic()
    out = event.get("out", os.path.join(TMP, "report.md"))
    if out.startswith("s3://"):
        bucket, key = _split(out)
        s3.put_object(Bucket=bucket, Key=key, Body=report.encode("utf-8"), ContentType="text/markdown")
    else:
        with open(out, "w", encoding="utf-8") as f:
            f.write(report)
    log("report", "ok", t, out=out)
    return {"rows": rows, "out": out}
