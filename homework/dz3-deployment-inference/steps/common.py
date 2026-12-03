"""Shared helpers of the steps that make start runs: settings, the registry stack, the state of homework 2.

Every step runs from this folder: `python -m steps.<name>` (the Makefile does it).
- Bucket names, roles and the model package group come from the outputs of the stack registry (./registry).
- What homework 2 left (features, the training run chosen as «current», its evaluation) is read from
  evidence/hw2_jobs.json: make start copies your own ../dz2-sagemaker-training/evidence/jobs.json there when
  it is complete, and the course's reference set otherwise.
- The candidate trial and its evaluation come from evidence/reference_jobs.json (the reference set).
- What these steps start is appended to evidence/jobs.json of this folder.
"""
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

TOPIC = Path(__file__).resolve().parent.parent
CONFIG = yaml.safe_load((TOPIC / "config" / "registry.yaml").read_text(encoding="utf-8"))
EVIDENCE = TOPIC / "evidence"
JOBS_FILE = EVIDENCE / "jobs.json"
HW2_FILE = EVIDENCE / "hw2_jobs.json"
REFERENCE_FILE = EVIDENCE / "reference_jobs.json"

# The SDK checks a job role with iam:SimulatePrincipalPolicy and asks for VPC actions the course
# role does not have; the jobs do not need them.
os.environ.setdefault("SAGEMAKER_VALIDATE_ROLE", "false")


def terraform_outputs(stack="registry"):
    out = subprocess.run(["terraform", f"-chdir={TOPIC / stack}", "output", "-json"],
                         check=True, capture_output=True, text=True).stdout
    values = {k: v["value"] for k, v in json.loads(out).items()}
    if not values:
        sys.exit(f"the stack {stack} has no outputs: run `make start` first")
    return values


def boto_session():
    import boto3
    return boto3.Session(region_name=CONFIG["region"])


def sdk_session(models_bucket, boto=None):
    """«Default bucket» = our models bucket, so the SDK never creates sagemaker-<region>-<account>."""
    from sagemaker.core.helper.session_helper import Session
    return Session(boto_session=boto or boto_session(), default_bucket=models_bucket, default_bucket_prefix="code")


def image_by_digest(boto, repository_url, tag):
    """<repository>@sha256:<digest>: a tag can be moved to another image, a digest cannot."""
    repo = repository_url.split("/", 1)[1]
    detail = boto.client("ecr").describe_images(repositoryName=repo, imageIds=[{"imageTag": tag}])["imageDetails"][0]
    return f"{repository_url}@{detail['imageDigest']}"


def assume(boto, role_arn, session_name):
    """A boto3 session as another role: the approver of the stack registry."""
    import boto3
    c = boto.client("sts").assume_role(RoleArn=role_arn, RoleSessionName=session_name, DurationSeconds=900)["Credentials"]
    return boto3.Session(aws_access_key_id=c["AccessKeyId"], aws_secret_access_key=c["SecretAccessKey"],
                         aws_session_token=c["SessionToken"], region_name=CONFIG["region"])


def git_commit():
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=TOPIC, check=True,
                              capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def load_jobs(path=JOBS_FILE):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save_jobs(jobs, path=JOBS_FILE):
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(jobs, indent=2, ensure_ascii=False), encoding="utf-8")


def record(kind, item):
    jobs = load_jobs()
    jobs.setdefault(kind, []).append({**item, "recorded_at": now()})
    save_jobs(jobs)
    return item


def latest(kind, jobs=None, **match):
    for item in reversed((jobs if jobs is not None else load_jobs()).get(kind, [])):
        if all(item.get(k) == v for k, v in match.items()):
            return item
    sys.exit(f"no {kind} entry {match or ''} in evidence/jobs.json: run `make start` first")


def completed_run(jobs):
    """The homework 2 run to register as «current» (run2, otherwise run1) or None."""
    runs = [t for t in jobs.get("training", []) if t.get("status") == "Completed" and t.get("model_uri")
            and "ddp_nodes" not in t]
    picked = next((found for wanted in CONFIG["current"]["runs"]
                   if (found := [t for t in runs if str(t.get("run", "")).startswith(wanted)])), [])
    return picked[-1] if picked else None


def homework2(path=HW2_FILE):
    """The state homework 2 left: features, the training run chosen as «current», its evaluation."""
    jobs = load_jobs(path)
    current = completed_run(jobs)
    if current is None:
        sys.exit(f"{path.name} has no completed run1 or run2: run `make start`")
    features = next((f for f in reversed(jobs.get("features", [])) if f.get("features_version") == current.get("features_version")), None)
    evaluation = next((e for e in reversed(jobs.get("evaluation", [])) if e.get("run") == current["run"]), None)
    if features is None or evaluation is None:
        sys.exit(f"{path.name} has no features or no evaluation job of {current['run']}: run `make start`")
    return {"current": current, "features": features, "evaluation": evaluation}


def dataset_manifest_value(features):
    """S3 key of the dataset version manifest; several keys are separated by spaces.

    A JSON list would carry [ " , which the API pattern of CustomerMetadataProperties does not allow."""
    return " ".join(m["key"] for m in features["manifests"])


def split_s3(uri):
    bucket, _, key = uri.removeprefix("s3://").partition("/")
    return bucket, key
