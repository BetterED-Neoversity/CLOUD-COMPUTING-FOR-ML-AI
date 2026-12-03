"""Validator of Topic 3: one raw file in, a validated file and a monthly manifest out.

Runs in the Lambda function of the stack ingest (handler tlc_prep.validator.handler) and locally:

    python -m tlc_prep.validator --file data/green_tripdata_2024-12.parquet --out out/
"""
import argparse
import base64
import hashlib
import json
import logging
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote_plus

import duckdb

from tlc_prep import rules as rules_module

logger = logging.getLogger("tlc_prep.validator")
logger.setLevel(logging.INFO)

CONTRACTS = Path(__file__).resolve().parent / "contracts"
# green_tripdata_2024-12.parquet, also with a suffix: green_tripdata_2024-12-part-007.parquet
FILE_NAME = re.compile(r"^(?P<dataset>[a-z]+)_tripdata_(?P<year>\d{4})-(?P<month>\d{2})(?P<part>-part-\d+)?\.parquet$")


class ContractViolation(Exception):
    """The file breaks the contract: a deterministic answer, the whole file goes to quarantine/."""


class PreconditionFailed(Exception):
    """A conditional write found the key in another state (HTTP 412)."""


def log(decision, **fields):
    """One structured record. With the JSON log format of Lambda the extra keys become JSON fields."""
    logger.info(decision, extra={"decision": decision, **fields})


# ---------------------------------------------------------------- contract and rules

def load_contract(dataset, version):
    path = CONTRACTS / f"{dataset}_{version}.json"
    if not path.exists():
        raise ContractViolation(f"no contract {dataset} {version}")
    return json.loads(path.read_text(encoding="utf-8"))


def rules_commit():
    """RULES_COMMIT from the build, otherwise a hash of the contracts and the rules."""
    if os.environ.get("RULES_COMMIT"):
        return os.environ["RULES_COMMIT"]
    digest = hashlib.sha256()
    for path in sorted(CONTRACTS.glob("*.json")) + [Path(rules_module.__file__)]:
        digest.update(path.read_bytes())
    return "sha256:" + digest.hexdigest()[:12]


def month_bounds(year, month):
    start = datetime(year, month, 1)
    end = datetime(year + (month == 12), month % 12 + 1, 1)
    return f"TIMESTAMP '{start:%Y-%m-%d %H:%M:%S}'", f"TIMESTAMP '{end:%Y-%m-%d %H:%M:%S}'"


def check_schema(columns, contract):
    """Compare (name, type) pairs of the file with the contract; return the problems."""
    expected = contract["columns"]
    actual = dict(columns)
    problems = []
    missing = [c for c in expected if c not in actual]
    extra = [c for c in actual if c not in expected]
    changed = [f"{c}: {actual[c]} instead of {expected[c]}" for c in expected if c in actual and actual[c] != expected[c]]
    if missing:
        problems.append("missing columns: " + ", ".join(missing))
    if extra:
        problems.append("unexpected columns: " + ", ".join(extra))
    if changed:
        problems.append("changed types: " + "; ".join(changed))
    return problems


def validate_file(path, year, month, contract, row_rules=None, max_bad_share=None, workdir=None):
    """Validate one local Parquet file.

    Returns a dict with rows, violations per rule and the paths of the good and the
    broken rows. Raises ContractViolation for a deterministic rejection of the whole
    file; any other exception (an unreadable file) is left to the caller.
    """
    row_rules = rules_module.ROW_RULES if row_rules is None else row_rules
    max_bad_share = rules_module.MAX_BAD_SHARE if max_bad_share is None else max_bad_share
    workdir = Path(workdir or tempfile.mkdtemp(prefix="tlc-validator-"))
    con = duckdb.connect()
    con.read_parquet(str(path)).create_view("f")
    columns = [(name, dtype) for name, dtype, *_ in con.execute("DESCRIBE f").fetchall()]
    problems = check_schema(columns, contract)
    if problems:
        raise ContractViolation(f"schema {contract['version']}: " + "; ".join(problems))

    rows = con.execute("SELECT count(*) FROM f").fetchone()[0]
    if rows == 0:
        raise ContractViolation("empty file")

    month_start, month_end = month_bounds(year, month)
    flags = ", ".join(
        f"coalesce(({sql.format(month_start=month_start, month_end=month_end)}), false) AS \"ok__{name}\""
        for name, sql in row_rules.items()
    )
    con.execute(f"CREATE TABLE checked AS SELECT *, {flags} FROM f")
    names = list(row_rules)
    violations = {
        name: con.execute(f'SELECT count(*) FROM checked WHERE NOT "ok__{name}"').fetchone()[0] for name in names
    }
    all_ok = " AND ".join(f'"ok__{n}"' for n in names) or "true"
    bad = con.execute(f"SELECT count(*) FROM checked WHERE NOT ({all_ok})").fetchone()[0]
    share = bad / rows
    if share > max_bad_share:
        raise ContractViolation(f"{bad} of {rows} rows ({share:.1%}) break row rules, more than {max_bad_share:.0%}: {violations}")

    data_columns = ", ".join(f'"{c}"' for c, _ in columns)
    good_path = workdir / "good.parquet"
    con.execute(f"COPY (SELECT {data_columns} FROM checked WHERE {all_ok}) TO '{good_path}' (FORMAT parquet, COMPRESSION zstd)")
    bad_path = None
    if bad:
        reasons = " , ".join(f"CASE WHEN NOT \"ok__{n}\" THEN '{n}' END" for n in names)
        bad_path = workdir / "rejected.parquet"
        con.execute(
            f"COPY (SELECT {data_columns}, list_filter([{reasons}], x -> x IS NOT NULL) AS _violations "
            f"FROM checked WHERE NOT ({all_ok})) TO '{bad_path}' (FORMAT parquet, COMPRESSION zstd)"
        )
    con.close()
    return {
        "rows_in": rows,
        "rows": rows - bad,
        "rows_quarantined": bad,
        "violations": violations,
        "good_path": good_path,
        "bad_path": bad_path,
    }


# ---------------------------------------------------------------- where the bytes go

def sha256_pair(body):
    digest = hashlib.sha256(body).digest()
    return digest.hex(), base64.b64encode(digest).decode()


class S3Store:
    """Bucket data through boto3 (in the Lambda image)."""

    def __init__(self, bucket, client=None):
        if client is None:
            import boto3  # in the Lambda base image; tests pass their own client

            client = boto3.client("s3")
        self.bucket, self.s3 = bucket, client

    @staticmethod
    def _code(error):
        response = getattr(error, "response", {}) or {}
        return str(response.get("Error", {}).get("Code", "")), response.get("ResponseMetadata", {}).get("HTTPStatusCode")

    def get(self, key, version_id=None):
        args = {"Bucket": self.bucket, "Key": key}
        if version_id:
            args["VersionId"] = version_id
        response = self.s3.get_object(**args)
        return response["Body"].read(), response.get("VersionId")

    def head(self, key):
        try:
            response = self.s3.head_object(Bucket=self.bucket, Key=key, ChecksumMode="ENABLED")
        except Exception as error:  # botocore ClientError, kept generic so that tests need no botocore
            code, status = self._code(error)
            if status == 404 or code in ("404", "NoSuchKey", "NotFound"):
                return None
            raise
        return {"etag": response["ETag"], "version_id": response.get("VersionId"),
                "checksum_sha256": response.get("ChecksumSHA256")}

    def put(self, key, body, checksum_sha256, content_type, if_none_match=False, if_match=None):
        args = {"Bucket": self.bucket, "Key": key, "Body": body, "ContentType": content_type,
                "ChecksumSHA256": checksum_sha256}
        if if_none_match:
            args["IfNoneMatch"] = "*"
        if if_match:
            args["IfMatch"] = if_match
        try:
            response = self.s3.put_object(**args)
        except Exception as error:
            code, status = self._code(error)
            if status == 412 or code == "PreconditionFailed":
                raise PreconditionFailed(key) from error
            raise
        return response.get("VersionId")


class LocalStore:
    """A folder that behaves like the bucket: conditional writes, a version per write."""

    def __init__(self, root):
        self.root = Path(root)

    def _path(self, key):
        return self.root / key

    def get(self, key, version_id=None):
        return self._path(key).read_bytes(), None

    def head(self, key):
        path = self._path(key)
        if not path.exists():
            return None
        hex_digest, b64 = sha256_pair(path.read_bytes())
        return {"etag": f'"{hex_digest[:32]}"', "version_id": f"local-{hex_digest[:16]}", "checksum_sha256": b64}

    def put(self, key, body, checksum_sha256, content_type, if_none_match=False, if_match=None):
        current = self.head(key)
        if if_none_match and current is not None:
            raise PreconditionFailed(key)
        if if_match and (current is None or current["etag"] != if_match):
            raise PreconditionFailed(key)
        if sha256_pair(body)[1] != checksum_sha256:
            raise ValueError(f"checksum mismatch for {key}")
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        return f"local-{sha256_pair(body)[0][:16]}"


# ---------------------------------------------------------------- one object

def layout(dataset, year, month, file_name):
    partition = f"year={year:04d}/month={month:02d}"
    return {
        "validated_key": f"validated/{dataset}/{partition}/{file_name}",
        "rejected_key": f"quarantine/{dataset}/{partition}/{file_name.removesuffix('.parquet')}.rejected.parquet",
        "quarantined_key": f"quarantine/{dataset}/{partition}/{file_name}",
        "reason_key": f"quarantine/{dataset}/{partition}/{file_name.removesuffix('.parquet')}.reason.json",
        "manifest_key": f"validated/manifests/{dataset}/{year:04d}-{month:02d}.json",
    }


def _put_once(store, key, body, content_type):
    """Write a key that must be written once; a duplicate delivery gets 412 and is fine."""
    _, b64 = sha256_pair(body)
    try:
        return store.put(key, body, b64, content_type, if_none_match=True), True
    except PreconditionFailed:
        return None, False


def _put_revision(store, key, body, content_type):
    """Overwrite on purpose: If-Match on the current ETag, so a parallel writer is detected."""
    _, b64 = sha256_pair(body)
    current = store.head(key)
    if current is None:
        return store.put(key, body, b64, content_type, if_none_match=True)
    return store.put(key, body, b64, content_type, if_match=current["etag"])


def process_object(store, key, version_id=None, mode="new", schema_version=None, producer="local",
                   row_rules=None, max_bad_share=None, workdir=None, receive_count=None):
    """Validate one raw object and write its results. Returns the decision record."""
    file_name = key.rsplit("/", 1)[-1]
    match = FILE_NAME.match(file_name)
    common = {"file_key": key, "source_version_id": version_id, "receive_count": receive_count}
    if not key.startswith("raw/") or not match:
        log("skipped", reason="not a trip file of raw/", **common)
        return {"decision": "skipped"}
    dataset, year, month = match["dataset"], int(match["year"]), int(match["month"])
    schema_version = schema_version or os.environ.get("SCHEMA_VERSION", "v1")
    keys = layout(dataset, year, month, file_name)
    started = time.monotonic()

    body, read_version = store.get(key, version_id)
    source_hex, _ = sha256_pair(body)
    workdir = Path(workdir or tempfile.mkdtemp(prefix="tlc-validator-"))
    local = workdir / file_name
    local.write_bytes(body)
    common.update(source_version_id=version_id or read_version, source_bytes=len(body))

    try:
        contract = load_contract(dataset, schema_version)
        result = validate_file(local, year, month, contract, row_rules, max_bad_share, workdir)
    except ContractViolation as violation:
        reason = {"file_key": key, "source_version_id": version_id or read_version, "source_sha256": source_hex,
                  "schema_version": schema_version, "rules_commit": rules_commit(), "reason": str(violation),
                  "decided_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "producer": producer}
        _put_once(store, keys["quarantined_key"], body, "application/vnd.apache.parquet")
        _put_once(store, keys["reason_key"], json.dumps(reason, indent=2).encode(), "application/json")
        log("quarantined", reason=str(violation), quarantine_key=keys["quarantined_key"],
            duration_s=round(time.monotonic() - started, 3), **common)
        return {"decision": "quarantined", "reason": str(violation), **keys}
    finally:
        local.unlink(missing_ok=True)

    good = result["good_path"].read_bytes()
    good_hex, good_b64 = sha256_pair(good)
    if mode == "revise":
        current = store.head(keys["validated_key"])
        if current is not None and current["checksum_sha256"] == good_b64 and store.head(keys["manifest_key"]) is not None:
            # make revise-month on the same validated bytes: nothing to revise, so no new version
            # and no new manifest event that would start a retraining in Topic 7
            log("unchanged", validated_key=keys["validated_key"], manifest_key=keys["manifest_key"],
                hint="the validated data already have these bytes", **common)
            return {"decision": "unchanged", **keys}
        validated_version = _put_revision(store, keys["validated_key"], good, "application/vnd.apache.parquet")
    else:
        validated_version, written = _put_once(store, keys["validated_key"], good, "application/vnd.apache.parquet")
        if not written:
            current = store.head(keys["validated_key"])
            if current is None or current["checksum_sha256"] != good_b64:
                # TLC re-published the month, or the rules changed: never overwrite silently.
                log("revision_detected", validated_key=keys["validated_key"],
                    hint="run make revise-month if the new file is the right one", **common)
                return {"decision": "revision_detected", **keys}
            validated_version = current["version_id"]

    if result["bad_path"] is not None:
        rejected = result["bad_path"].read_bytes()
        (_put_revision if mode == "revise" else _put_once)(store, keys["rejected_key"], rejected, "application/vnd.apache.parquet")

    manifest = {
        "month": f"{year:04d}-{month:02d}",
        "dataset": dataset,
        "key": keys["validated_key"],
        "version_id": validated_version,
        "sha256": good_hex,
        "checksum_sha256": good_b64,
        "rows": result["rows"],
        "schema_version": schema_version,
        "rules_commit": rules_commit(),
        "source": {"key": key, "version_id": version_id or read_version, "sha256": source_hex, "rows": result["rows_in"]},
        "rows_quarantined": result["rows_quarantined"],
        "quarantine_key": keys["rejected_key"] if result["bad_path"] is not None else None,
        "rule_violations": result["violations"],
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "producer": producer,
    }
    body = json.dumps(manifest, indent=2).encode()
    if mode == "revise":
        _put_revision(store, keys["manifest_key"], body, "application/json")
        manifest_written = True
    else:
        _, manifest_written = _put_once(store, keys["manifest_key"], body, "application/json")
    decision = "validated" if manifest_written else "duplicate"
    log(decision, validated_key=keys["validated_key"], manifest_key=keys["manifest_key"], rows=result["rows"],
        rows_quarantined=result["rows_quarantined"], rule_violations=result["violations"],
        duration_s=round(time.monotonic() - started, 3), **common)
    return {"decision": decision, "manifest": manifest, **keys}


# ---------------------------------------------------------------- Lambda

def _s3_records(message_body):
    """S3 records of one SQS message; the test event of a new notification has none."""
    body = json.loads(message_body)
    if body.get("Event") == "s3:TestEvent":
        log("skipped", reason="s3:TestEvent of a new notification configuration")
        return []
    return [(r["s3"]["object"]["key"], r["s3"]["object"].get("versionId")) for r in body.get("Records", [])]


def handler(event, context=None, store=None):
    """SQS batch in, partial batch response out: only the failed messages come back."""
    producer = f"{getattr(context, 'function_name', 'lambda')}/{getattr(context, 'aws_request_id', '-')}"
    store = store or S3Store(os.environ["DATA_BUCKET"])
    if event.get("action") == "revise":
        # make revise-month: a direct invocation, not a queue message
        return process_object(store, event["key"], event.get("version_id"), mode="revise", producer=producer)

    failures = []
    for record in event.get("Records", []):
        receive_count = int(record.get("attributes", {}).get("ApproximateReceiveCount", 0))
        try:
            for key, version_id in _s3_records(record["body"]):
                process_object(store, unquote_plus(key), version_id, producer=producer, receive_count=receive_count)
        except Exception as error:  # unknown or transient: retry, then DLQ
            logger.exception("failed", extra={"decision": "failed", "message_id": record.get("messageId"),
                                              "receive_count": receive_count, "error": repr(error)})
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}


# ---------------------------------------------------------------- command line

class _JsonFormatter(logging.Formatter):
    """Local imitation of the Lambda JSON log format: message, level and the extra keys."""

    skip = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}

    def format(self, record):
        data = {"timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"), "level": record.levelname,
                "message": record.getMessage()}
        data.update({k: v for k, v in vars(record).items() if k not in self.skip})
        return json.dumps(data, ensure_ascii=False, default=str)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m tlc_prep.validator")
    parser.add_argument("--file", required=True, help="raw Parquet file, e.g. data/green_tripdata_2024-12.parquet")
    parser.add_argument("--out", required=True, help="folder that plays the bucket data")
    parser.add_argument("--schema-version", default="v1")
    parser.add_argument("--revise", action="store_true", help="overwrite with If-Match, as make revise-month does")
    args = parser.parse_args(argv)

    handler_ = logging.StreamHandler(sys.stdout)
    handler_.setFormatter(_JsonFormatter())
    logger.handlers[:] = [handler_]
    logger.propagate = False

    store = LocalStore(args.out)
    key = "raw/" + Path(args.file).name
    raw = Path(args.out) / key
    raw.parent.mkdir(parents=True, exist_ok=True)
    if not raw.exists() or raw.read_bytes() != Path(args.file).read_bytes():
        raw.write_bytes(Path(args.file).read_bytes())
    result = process_object(store, key, mode="revise" if args.revise else "new", schema_version=args.schema_version)
    return 0 if result["decision"] in ("validated", "duplicate", "quarantined", "skipped") else 1


if __name__ == "__main__":
    sys.exit(main())
