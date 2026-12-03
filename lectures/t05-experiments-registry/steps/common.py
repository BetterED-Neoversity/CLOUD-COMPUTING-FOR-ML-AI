"""Shared helpers of the Topic 5 steps: settings, names, tags, the registry stack, Topic 4's state.

Every step runs from the topic folder: `python -m steps.<name>` (the Makefile does it).
- Names and tags come from tlc_prep.naming (TLC_NAME_PREFIX, TLC_OWNER), as in every topic.
- Bucket names, roles and the MLflow App come from the outputs of the stack registry.
- What Topic 4 left (features, the homework 2 run, its evaluation) is read from
  ../../homework/dz2-sagemaker-training/evidence/jobs.json, the file Topic 4's launchers write.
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
FOR_STUDENT = next(p for p in (TOPIC.parents[1], TOPIC.parents[2] / "students")
                   if (p / "homework" / "dz2-sagemaker-training" / "jobs" / "train.py").exists())
T04 = FOR_STUDENT / "homework" / "dz2-sagemaker-training"
sys.path.insert(0, str(FOR_STUDENT / "lectures" / "t02-iac-containers" / "tlc-prep" / "src"))
from tlc_prep.naming import course_tags, name, name_prefix  # noqa: E402

CONFIG = yaml.safe_load((TOPIC / "config" / "registry.yaml").read_text(encoding="utf-8"))
EVIDENCE = TOPIC / "evidence"
JOBS_FILE = EVIDENCE / "jobs.json"

# The SDK checks a job role with iam:SimulatePrincipalPolicy and asks for VPC actions the course
# role does not have; the jobs do not need them (Topic 4, launch/common.py).
os.environ.setdefault("SAGEMAKER_VALIDATE_ROLE", "false")


def terraform_outputs(stack="registry"):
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
    """«Default bucket» = our models bucket, so the SDK never creates sagemaker-<region>-<account>."""
    from sagemaker.core.helper.session_helper import Session
    return Session(boto_session=boto or boto_session(), default_bucket=models_bucket, default_bucket_prefix="code")


def image_by_digest(boto, repository_url, tag):
    """<repository>@sha256:<digest>: a tag can be moved to another image, a digest cannot."""
    repo = repository_url.split("/", 1)[1]
    detail = boto.client("ecr").describe_images(repositoryName=repo, imageIds=[{"imageTag": tag}])["imageDetails"][0]
    return f"{repository_url}@{detail['imageDigest']}"


def assume(boto, role_arn, session_name):
    """A boto3 session as another role: the approver or the trainer of the stack registry."""
    import boto3
    c = boto.client("sts").assume_role(RoleArn=role_arn, RoleSessionName=session_name, DurationSeconds=900)["Credentials"]
    return boto3.Session(aws_access_key_id=c["AccessKeyId"], aws_secret_access_key=c["SecretAccessKey"],
                         aws_session_token=c["SessionToken"], region_name=CONFIG["region"])


def training_tags(component):
    from sagemaker.core.training.configs import Tag
    return [Tag(key=t["Key"], value=t["Value"]) for t in course_tags(component)]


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


def record(kind, item):
    jobs = load_jobs()
    jobs.setdefault(kind, []).append({**item, "recorded_at": now()})
    EVIDENCE.mkdir(exist_ok=True)
    JOBS_FILE.write_text(json.dumps(jobs, indent=2, ensure_ascii=False), encoding="utf-8")
    return item


def latest(kind, jobs=None, **match):
    for item in reversed((jobs if jobs is not None else load_jobs()).get(kind, [])):
        if all(item.get(k) == v for k, v in match.items()):
            return item
    sys.exit(f"no {kind} entry {match or ''} in evidence/jobs.json: run the previous step first")


def homework2():
    """The state Topic 4 left: features, the training run chosen as «current», its evaluation."""
    jobs = load_jobs(T04 / "evidence" / "jobs.json")
    if not jobs:
        sys.exit(f"{T04 / 'evidence' / 'jobs.json'} is missing: finish homework 2 or run `make restore-checkpoint`")
    runs = [t for t in jobs.get("training", []) if t.get("status") == "Completed" and t.get("model_uri")
            and "ddp_nodes" not in t]
    # run2 if homework 2 has it, otherwise run1 (the config lists them in that order)
    picked = next((found for wanted in CONFIG["current"]["runs"]
                   if (found := [t for t in runs if t["run"].startswith(wanted)])), [])
    if not picked:
        sys.exit("homework 2 has no completed run1 or run2: run `make restore-checkpoint`")
    current = picked[-1]
    features = next(f for f in reversed(jobs["features"]) if f["features_version"] == current["features_version"])
    evaluation = next((e for e in reversed(jobs.get("evaluation", [])) if e["run"] == current["run"]), None)
    if evaluation is None:
        sys.exit(f"run {current['run']} has no evaluation job: run `make -C ../../homework/dz2-sagemaker-training evaluate` first")
    return {"current": current, "features": features, "evaluation": evaluation}


def mlflow_experiment(out):
    """Set the MLflow App as the tracking server and your experiment <prefix>-eta as the active one.

    The artifacts go to s3://<models bucket>/mlflow/: the MLflow client writes them with your own
    credentials. The course account has one App for everyone with workspaces turned on: each student
    works in the workspace <prefix>, whose artifact root is that prefix of his own bucket (such an App
    refuses an artifact location per experiment). Your own App has no workspaces, so there the
    experiment carries the location. A deleted experiment is only marked as deleted, so it is restored.
    Selecting the workspace also sets MLFLOW_WORKSPACE, which the launchers pass on to the jobs."""
    import mlflow
    from mlflow.exceptions import MlflowException
    mlflow.set_tracking_uri(out["mlflow_app_arn"])
    exp_name, root = out["mlflow_experiment"], f"s3://{out['models_bucket']}/mlflow"
    location = None
    try:
        workspaces = {w.name: w for w in mlflow.list_workspaces()}
    except MlflowException:  # an App without workspaces
        location = f"{root}/{exp_name}"
    else:
        ws = out["name_prefix"]
        if ws not in workspaces:
            mlflow.create_workspace(ws, description=f"experiments of {ws}", default_artifact_root=root)
        elif workspaces[ws].default_artifact_root != root:
            mlflow.update_workspace(ws, default_artifact_root=root)
        mlflow.set_workspace(ws)
    found = mlflow.get_experiment_by_name(exp_name)
    if found is None:
        mlflow.create_experiment(exp_name, artifact_location=location)
    elif found.lifecycle_stage == "deleted":
        mlflow.MlflowClient().restore_experiment(found.experiment_id)
    mlflow.set_experiment(exp_name)
    return exp_name


def dataset_manifest_value(features):
    """S3 key of the dataset version manifest; several keys are separated by spaces.

    A JSON list would carry [ " , which the API pattern of CustomerMetadataProperties does not allow."""
    return " ".join(m["key"] for m in features["manifests"])


def split_s3(uri):
    bucket, _, key = uri.removeprefix("s3://").partition("/")
    return bucket, key
