"""make restore-checkpoint: validated/ and the monthly manifests without the Lambda.

    python scripts/checkpoint.py [--months 2024-10 2024-11 2024-12] [--core ../dz1-iac-containers/core]

For a stack whose Lambda has not done its work (yet). It runs the same validator code
(tlc_prep.validator, the copy in tlc-prep/) on your laptop against the data bucket of core through
the AWS CLI: the raw file is uploaded if it is missing, then validated with the same rules and
written with the same conditional writes. If the Lambda processes the same file at the same time,
one of the two writers gets 412 and the result is still one manifest. It needs only core, not the
stack ingest, so it works before the stack exists.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "tlc-prep" / "src"))

from tlc_prep import validator  # noqa: E402


class CliStore:
    """The bucket through the AWS CLI, with the interface of validator.S3Store."""

    def __init__(self, bucket):
        self.bucket = bucket

    def _run(self, *args):
        return subprocess.run(["aws", "s3api", *args, "--bucket", self.bucket, "--output", "json"],
                              capture_output=True, text=True)

    def get(self, key, version_id=None):
        with tempfile.NamedTemporaryFile() as tmp:
            args = ["get-object", "--key", key, tmp.name] + (["--version-id", version_id] if version_id else [])
            done = self._run(*args)
            if done.returncode:
                raise RuntimeError(done.stderr.strip())
            return Path(tmp.name).read_bytes(), json.loads(done.stdout).get("VersionId")

    def head(self, key):
        done = self._run("head-object", "--key", key, "--checksum-mode", "ENABLED")
        if done.returncode:
            if "404" in done.stderr or "Not Found" in done.stderr:
                return None
            raise RuntimeError(done.stderr.strip())
        meta = json.loads(done.stdout)
        return {"etag": meta["ETag"], "version_id": meta.get("VersionId"), "checksum_sha256": meta.get("ChecksumSHA256")}

    def put(self, key, body, checksum_sha256, content_type, if_none_match=False, if_match=None):
        with tempfile.NamedTemporaryFile() as tmp:
            Path(tmp.name).write_bytes(body)
            args = ["put-object", "--key", key, "--body", tmp.name, "--content-type", content_type,
                    "--checksum-sha256", checksum_sha256]
            if if_none_match:
                args += ["--if-none-match", "*"]
            if if_match:
                args += ["--if-match", if_match]
            done = self._run(*args)
        if done.returncode:
            if "PreconditionFailed" in done.stderr or "(412)" in done.stderr:
                raise validator.PreconditionFailed(key)
            raise RuntimeError(done.stderr.strip())
        return json.loads(done.stdout).get("VersionId")


def data_bucket(core):
    done = subprocess.run(["terraform", f"-chdir={core}", "output", "-json", "buckets"], capture_output=True, text=True)
    if done.returncode or not done.stdout.strip():
        sys.exit(f"{core} has no outputs: finish homework 1 first (make up in ../dz1-iac-containers)")
    return json.loads(done.stdout)["data"]


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python scripts/checkpoint.py", description=__doc__.splitlines()[0])
    parser.add_argument("--months", nargs="+", default=["2024-10", "2024-11", "2024-12"])
    parser.add_argument("--core", default=str(HERE.parent / "dz1-iac-containers" / "core"), help="the stack core of homework 1")
    args = parser.parse_args(argv)
    bucket = data_bucket(args.core)
    store = CliStore(bucket)
    for month in args.months:
        key = f"raw/green_tripdata_{month}.parquet"
        if store.head(key) is None:
            local = HERE / "data" / "raw" / f"green_tripdata_{month}.parquet"
            if not local.exists():
                sys.exit(f"{local} is missing: make download MONTH={month}")
            subprocess.run(["aws", "s3", "cp", str(local), f"s3://{bucket}/{key}"], check=True)
        result = validator.process_object(store, key, producer="local")
        print(f"{month}: {result['decision']}")


if __name__ == "__main__":
    main()
