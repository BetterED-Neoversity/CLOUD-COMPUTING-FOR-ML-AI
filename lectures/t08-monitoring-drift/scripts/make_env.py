"""monitor.env: the names the scripts of homework 4 need, from the stacks of Topics 2, 3, 6 and 7.

    python3 scripts/make_env.py > monitor.env      # `make env` does this; then `source monitor.env`

It reads `terraform output -json` of core, ingest, serve and pipeline in their folders of the
course repository, so it works before the stack observe exists (step 0 of the homework). Each of
those folders must have been initialised (`make init` there) in your copy. The names of observe
itself are built from the prefix, as observe builds them.
"""
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STACKS = {
    "core": ROOT.parent / "homework" / "dz1-iac-containers" / "core",
    "ingest": ROOT.parent / "homework" / "dz2-sagemaker-training" / "ingest",
    "serve": ROOT.parent / "homework" / "dz3-deployment-inference" / "serve",
    "pipeline": ROOT / "t07-mlops-pipelines" / "pipeline",
}


def outputs(folder):
    result = subprocess.run(["terraform", f"-chdir={folder}", "output", "-json"], capture_output=True, text=True)
    if result.returncode != 0 or not result.stdout.strip() or result.stdout.strip() == "{}":
        raise SystemExit(f"no outputs in {folder}: run `make init` and `make up` there first")
    return {k: v["value"] for k, v in json.loads(result.stdout).items()}


def variables(o, prefix, owner):
    core, ingest, serve, pipeline = o["core"], o["ingest"], o["serve"], o["pipeline"]
    return {
        "TLC_NAME_PREFIX": prefix,
        "TLC_OWNER": owner,
        "DATA_BUCKET": core["buckets"]["data"],
        "MODELS_BUCKET": core["buckets"]["models"],
        "JOB_ROLE_ARN": core["roles"]["sagemaker_job"],
        "PIPELINE_ROLE_ARN": core["roles"]["sagemaker_job"],
        "ECR_REPOSITORY_URL": core["ecr_repository_url"],
        "ATHENA_WORKGROUP": ingest["athena"]["workgroup"],
        "ATHENA_DATABASE": ingest["athena"]["database"],
        "ATHENA_TRIPS_TABLE": ingest["athena"]["tables"]["validated_green"],
        "ENDPOINT": serve["endpoint"]["name"],
        "VARIANT": serve["endpoint"]["variant_name"],
        "FRONT_LOG_GROUP": serve["front"]["log_group"],
        "PREDICTION_LOG_PREFIX": serve["prediction_log"]["s3_prefix"].strip("/"),
        "PREDICTION_LOG_TABLE": serve["prediction_log"]["table"],
        "REPLAY_PARAMETER": serve["replay"]["parameter_name"],
        "TRAIN_PIPELINE": pipeline["pipeline"]["name"],
        "CD_FUNCTION": pipeline["cd"]["function_name"],
        "ROLLBACK_PARAMETER": pipeline["cd"]["rollback_parameter"],
        "MONITOR_NAMESPACE": f"{prefix}/eta-monitor",
        "MONITOR_PIPELINE": f"{prefix}-eta-monitor",
    }


def main(read=outputs):
    prefix = os.environ.get("TLC_NAME_PREFIX", "tlc")
    owner = os.environ.get("TLC_OWNER") or os.environ.get("OWNER")
    if not owner:
        raise SystemExit("export OWNER=<your nick> first (the value of the tag owner)")
    values = variables({k: read(v) for k, v in STACKS.items()}, prefix, owner)
    for key, value in values.items():
        print(f"export {key}={shlex.quote(str(value))}")
    return values


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
