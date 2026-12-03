"""First step of eta-train: the training-set manifest from the monthly manifests.

    python3 build_trainset.py --bucket <data bucket> \
        --new-month-manifest validated/manifests/green/2025-01.json \
        --window-months 3 --train-from "" --test-to 2025-01-24 \
        --code-version <git sha> --execution-arn <arn> --out /opt/ml/processing/output/trainset

It decides which months are train, valid and test (the window rule), checks
that a manifest exists for every one of them, and writes:

- <out>/trainset.json: the training-set manifest and the flag is_new, read by the
  pipeline through a PropertyFile;
- s3://<bucket>/training-sets/green/<trainset_id>.json: the same manifest, kept for lineage;
- s3://<bucket>/training-sets/green/markers/<trainset_id>-<code_version>[-<run_tag>].json with
  If-None-Match: *. 412 means this set was already trained with this code:
  is_new = false, and the pipeline ends without training. A deliberate rerun (a new
  threshold, a failed run) passes RunTag: a new tag gives a new marker.

Every step prints one JSON line, as the other course code does.
"""
import argparse
import calendar
import hashlib
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

DATASET = "green"
MANIFESTS = f"validated/manifests/{DATASET}/"
TRAINSETS = f"training-sets/{DATASET}/"
VALID_DAYS = 7


def log(step, status, **extra):
    record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "step": step, "status": status}
    record.update(extra)
    print(json.dumps(record, ensure_ascii=False), flush=True)


class WindowError(ValueError):
    """The window cannot be built: the step fails and the pipeline execution is Failed."""


def month_of(manifest_key):
    found = re.fullmatch(re.escape(MANIFESTS) + r"(\d{4})-(\d{2})\.json", manifest_key)
    if not found:
        raise WindowError(f"{manifest_key!r} is not a monthly manifest {MANIFESTS}<yyyy-mm>.json")
    return date(int(found.group(1)), int(found.group(2)), 1)


def add_months(first_day, n):
    index = first_day.year * 12 + first_day.month - 1 + n
    return date(index // 12, index % 12 + 1, 1)


def last_day(first_day):
    return first_day.replace(day=calendar.monthrange(first_day.year, first_day.month)[1])


def months_between(start, end):
    """First days of every month that the dates start..end touch."""
    months, current = [], start.replace(day=1)
    while current <= end:
        months.append(current)
        current = add_months(current, 1)
    return months


def parse_date(text, name):
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise WindowError(f"{name} = {text!r} is not a date yyyy-mm-dd") from None


def window(new_month, window_months, train_from=None, test_to=None):
    """Date ranges of train, valid and test for the month new_month (its first day).

    In months: train = the first window_months - 1 months before new_month, valid = the
    month before it, test = new_month up to test_to (default: its last day).
    With train_from: train = train_from .. 8 days before new_month, valid = the 7 days
    before new_month, test as above.
    """
    if window_months < 2:
        raise WindowError("WindowMonths must be at least 2: one month or more for train and one for valid")
    test_end = test_to or last_day(new_month)
    if not new_month <= test_end <= last_day(new_month):
        raise WindowError(f"TestTo = {test_end} is outside the new month {new_month:%Y-%m}")

    if train_from is None:
        train_start = add_months(new_month, -window_months)
        valid_start = add_months(new_month, -1)
        train_end = valid_start - timedelta(days=1)
    else:
        valid_start = new_month - timedelta(days=VALID_DAYS)
        train_start, train_end = train_from, valid_start - timedelta(days=1)
        if train_start > train_end:
            raise WindowError(f"TrainFrom = {train_from} leaves no days for train before {valid_start}")
    valid_end = new_month - timedelta(days=1)
    return {
        "train": (train_start, train_end),
        "valid": (valid_start, valid_end),
        "test": (new_month, test_end),
    }


def read_manifest(s3, bucket, key):
    """The monthly manifest and the VersionId of its object, or None when it is missing."""
    try:
        response = s3.get_object(Bucket=bucket, Key=key)
    except s3.exceptions.NoSuchKey:
        return None
    return json.loads(response["Body"].read()), response.get("VersionId")


def build(s3, bucket, new_month_manifest, window_months, train_from="", test_to=""):
    """The training-set manifest; raises WindowError when a month of the window is missing."""
    new_month = month_of(new_month_manifest)
    ranges = window(new_month, window_months, parse_date(train_from, "TrainFrom"), parse_date(test_to, "TestTo"))

    needed = sorted({m for start, end in ranges.values() for m in months_between(start, end)})
    found, missing = {}, []
    for month in needed:
        key = f"{MANIFESTS}{month:%Y-%m}.json"
        manifest = read_manifest(s3, bucket, key)
        if manifest is None:
            missing.append(key)
            continue
        body, version_id = manifest
        found[month] = {
            "month": f"{month:%Y-%m}",
            "manifest_key": key,
            "manifest_version_id": version_id,
            "key": body["key"],
            "version_id": body["version_id"],
            "sha256": body["sha256"],
            "rows": body["rows"],
            "schema_version": body["schema_version"],
        }
    if missing:
        raise WindowError("no manifest for: " + ", ".join(missing) + ". A month without a manifest is not complete.")

    roles = {
        role: {"from": start.isoformat(), "to": end.isoformat(), "months": [found[m] for m in months_between(start, end)]}
        for role, (start, end) in ranges.items()
    }
    rule = {
        "window_months": window_months,
        "train_from": train_from or None,
        "test_to": test_to or None,
    }
    if train_from:
        rule["valid_days"] = VALID_DAYS
    canonical = json.dumps({"dataset": DATASET, "rule": rule, "roles": roles}, sort_keys=True, separators=(",", ":"))
    return {
        "schema_version": "1",
        "trainset_id": hashlib.sha256(canonical.encode()).hexdigest()[:16],
        "dataset": DATASET,
        "new_month": f"{new_month:%Y-%m}",
        "rule": rule,
        "roles": roles,
    }


def claim(s3, bucket, trainset, code_version, execution_arn, run_tag=""):
    """Write the marker with If-None-Match: *. True for the first execution, False after it."""
    tag = f"-{run_tag}" if run_tag else ""
    marker = f"{TRAINSETS}markers/{trainset['trainset_id']}-{code_version}{tag}.json"
    body = json.dumps({"pipeline_execution_arn": execution_arn, "created_at": _now()}).encode()
    try:
        s3.put_object(Bucket=bucket, Key=marker, Body=body, IfNoneMatch="*", ContentType="application/json")
    except s3.exceptions.ClientError as exc:
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        # 412: the marker exists; 409: another execution is writing it right now
        if status in (409, 412):
            return marker, False
        raise
    return marker, True


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main(argv=None, s3=None):
    parser = argparse.ArgumentParser(prog="build_trainset.py")
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--new-month-manifest", required=True)
    parser.add_argument("--window-months", type=int, default=3)
    parser.add_argument("--train-from", default="")
    parser.add_argument("--test-to", default="")
    parser.add_argument("--code-version", default="local")
    parser.add_argument("--run-tag", default="", help="a deliberate rerun of the same set: a new tag, a new marker")
    parser.add_argument("--execution-arn", default="local")
    parser.add_argument("--out", default="/opt/ml/processing/output/trainset")
    args = parser.parse_args(argv)

    if s3 is None:
        import boto3  # the processing image of tlc-prep has it (shared change of Topic 7)

        s3 = boto3.client("s3")

    try:
        trainset = build(s3, args.bucket, args.new_month_manifest, args.window_months, args.train_from, args.test_to)
    except WindowError as exc:
        log("build_trainset", "failed", error=str(exc), new_month_manifest=args.new_month_manifest)
        return 1
    log("window", "ok", trainset_id=trainset["trainset_id"],
        **{role: f"{r['from']}..{r['to']}" for role, r in trainset["roles"].items()})

    marker, is_new = claim(s3, args.bucket, trainset, args.code_version, args.execution_arn, args.run_tag)
    trainset.update(code_version=args.code_version, run_tag=args.run_tag or None, marker_key=marker, is_new=is_new,
                    pipeline_execution_arn=args.execution_arn, created_at=_now(), created_by="build-trainset")
    log("marker", "new" if is_new else "exists", marker=marker)

    body = json.dumps(trainset, ensure_ascii=False, indent=2)
    try:
        s3.put_object(Bucket=args.bucket, Key=f"{TRAINSETS}{trainset['trainset_id']}.json", Body=body.encode(),
                      IfNoneMatch="*", ContentType="application/json")
    except s3.exceptions.ClientError as exc:
        if exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") not in (409, 412):
            raise
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "trainset.json"), "w", encoding="utf-8") as f:
        f.write(body)
    log("build_trainset", "ok", is_new=is_new, out=args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
