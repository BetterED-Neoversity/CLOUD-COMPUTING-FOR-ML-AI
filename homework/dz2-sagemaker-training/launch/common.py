"""Shared helpers of the launchers: settings, names, tags, S3 locations, the SDK session.

Every launcher runs from the topic folder: `python -m launch.<name>` (the Makefile does it).
Bucket names and the role come from the outputs of the train stack, never from a pattern.
What each launcher started is appended to evidence/jobs.json, so a closed terminal loses nothing.
"""
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

TOPIC = Path(__file__).resolve().parent.parent
# tlc_prep.naming comes from the library of this folder
sys.path.insert(0, str(TOPIC / "tlc-prep" / "src"))
from tlc_prep.naming import course_tags, name  # noqa: E402

CONFIG = yaml.safe_load((TOPIC / "config" / "course.yaml").read_text(encoding="utf-8"))
JOBS_FILE = TOPIC / "evidence" / "jobs.json"

# SDK 3.25.0 checks the role with iam:SimulatePrincipalPolicy before a training job and requires
# the EC2 network-interface actions that only jobs inside a VPC use. The course role does not have
# them on purpose, so the check would refuse it. The job itself does not need them.
os.environ.setdefault("SAGEMAKER_VALIDATE_ROLE", "false")


def terraform_outputs(stack="train"):
    out = subprocess.run(["terraform", f"-chdir={TOPIC / stack}", "output", "-json"],
                         check=True, capture_output=True, text=True).stdout
    values = {k: v["value"] for k, v in json.loads(out).items()}
    if not values:
        sys.exit(f"the stack {stack} has no outputs: run `make up` first")
    return values


def boto_session():
    import boto3
    return boto3.Session(region_name=CONFIG["region"])


def sdk_session(models_bucket, boto=None):
    """SDK session whose «default bucket» is our models bucket.

    Without default_bucket the SDK uploads code to sagemaker-<region>-<account> and creates that
    bucket if it is missing; the course role cannot read it, and the bucket is not ours to keep.
    """
    from sagemaker.core.helper.session_helper import Session
    return Session(boto_session=boto or boto_session(), default_bucket=models_bucket, default_bucket_prefix="code")


def image_uri(boto, repository_url, tag=None):
    """<repository>@sha256:<digest> of the processing image: a tag can move, a digest cannot."""
    tag = tag or os.environ.get("TLC_IMAGE_TAG") or sys.exit("TLC_IMAGE_TAG is not set: run the launchers through make (it sets processing-$(VERSION))")
    repo = repository_url.split("/", 1)[1]
    detail = boto.client("ecr").describe_images(repositoryName=repo, imageIds=[{"imageTag": tag}])["imageDetails"][0]
    return f"{repository_url}@{detail['imageDigest']}"


def processing_tags(component):
    """ScriptProcessor takes tags as dicts {Key, Value}."""
    return course_tags(component)


def training_tags(component):
    """ModelTrainer takes a list of Tag(key=..., value=...)."""
    from sagemaker.core.training.configs import Tag
    return [Tag(key=t["Key"], value=t["Value"]) for t in course_tags(component)]


def run_id(prefix="run"):
    return f"{prefix}-{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d-%H%M%S')}"


def load_jobs():
    if JOBS_FILE.exists():
        return json.loads(JOBS_FILE.read_text(encoding="utf-8"))
    return {"features": [], "training": [], "evaluation": []}


def record(kind, item):
    jobs = load_jobs()
    jobs.setdefault(kind, []).append({**item, "recorded_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
    JOBS_FILE.parent.mkdir(exist_ok=True)
    JOBS_FILE.write_text(json.dumps(jobs, indent=2), encoding="utf-8")
    return jobs


def latest(kind, **match):
    for item in reversed(load_jobs().get(kind, [])):
        if all(item.get(k) == v for k, v in match.items()):
            return item
    sys.exit(f"evidence/jobs.json has no {kind} entry {match or ''}: run the previous step first")


def split_s3(uri):
    bucket, _, key = uri.removeprefix("s3://").partition("/")
    return bucket, key
