"""What `make start` and `make env` share: who you are, where the state is, what the earlier stacks gave.

Everything here reads: no function creates anything in your account. The AWS clients come in
through `Aws`, so the tests of this folder run with fakes and no account.
"""
import json
import re
import subprocess
from pathlib import Path

REGION = "us-east-1"
STATE_KEYS = {
    "core": "core/terraform.tfstate",
    "ingest": "ingest/terraform.tfstate",
    "serve": "serve/terraform.tfstate",
    "pipeline": "pipeline/terraform.tfstate",
}


class Stop(SystemExit):
    """A reason to stop with a one-line fix; the message is what the student reads."""


class Aws:
    """The clients of this homework, created on first use."""

    def __init__(self, region=REGION):
        self.region = region
        self._clients = {}

    def _client(self, name):
        if name not in self._clients:
            import boto3

            self._clients[name] = boto3.client(name, region_name=self.region)
        return self._clients[name]

    s3 = property(lambda self: self._client("s3"))
    sagemaker = property(lambda self: self._client("sagemaker"))
    ecr = property(lambda self: self._client("ecr"))
    sts = property(lambda self: self._client("sts"))


def error_code(exc):
    return getattr(exc, "response", {}).get("Error", {}).get("Code", "")


def read_tfvars(path):
    """key = "value" lines of a tfvars file; missing file: empty."""
    values = {}
    path = Path(path)
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            m = re.match(r'^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*"(.*)"\s*$', line)
            if m:
                values[m.group(1)] = m.group(2)
    return values


def owner_and_prefix(core, env):
    """The nick and the name prefix: core/terraform.tfvars first, then the shell, so a new terminal needs no export."""
    v = read_tfvars(Path(core) / "terraform.tfvars")
    owner = v.get("owner") or env.get("OWNER") or env.get("TLC_OWNER")
    if not owner:
        raise Stop("no nick: finish homework 1 (core/terraform.tfvars has it) or export TLC_OWNER=<your nick>")
    prefix = v.get("name_prefix") or env.get("TLC_NAME_PREFIX") or f"tlc-{owner}"
    return owner, prefix


def boundary_arn(core, env, platform_value):
    """The permissions boundary: core/terraform.tfvars, then the shell, then the platform. Empty in your own account."""
    v = read_tfvars(Path(core) / "terraform.tfvars")
    found = v.get("permissions_boundary_arn") or env.get("PERMISSIONS_BOUNDARY_ARN") or env.get("TLC_BOUNDARY_ARN")
    return found if found else platform_value()


def platform_value_runner(script):
    """A function that runs scripts/platform_value.sh boundary and returns its value."""
    def run():
        done = subprocess.run([str(script), "boundary"], capture_output=True, text=True)
        if done.returncode != 0:
            raise Stop("no AWS session for the platform boundary: aws login, then export AWS_PROFILE=course")
        return done.stdout.strip()
    return run


def state_bucket(core):
    backend = Path(core) / "backend.hcl"
    if not backend.is_file():
        raise Stop(f"{backend} is missing: finish homework 1 (make bootstrap, make up in ../dz1-iac-containers)")
    m = re.search(r'^\s*bucket\s*=\s*"([^"]+)"', backend.read_text(encoding="utf-8"), re.M)
    if not m:
        raise Stop(f"{backend} has no bucket line")
    return m.group(1)


def read_state(s3, bucket, key):
    """(outputs, resources) of a Terraform state in S3; (None, 0) when there is no such state."""
    try:
        body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    except Exception as exc:  # botocore ClientError, or a fake raising the same shape
        if error_code(exc) in ("NoSuchKey", "404", "NoSuchBucket"):
            return None, 0
        raise
    state = json.loads(body)
    outputs = {k: v.get("value") for k, v in (state.get("outputs") or {}).items()}
    return (outputs or None), len(state.get("resources") or [])


def stack_reader(s3, bucket):
    """read(name) -> the outputs of a stack, as make_env needs them."""
    def read(name):
        outputs, _ = read_state(s3, bucket, STATE_KEYS[name])
        if not outputs:
            raise Stop(f"no outputs of the stack {name} in s3://{bucket}/{STATE_KEYS[name]}: run make start")
        return outputs
    return read


def image_digest(ecr, repository, tag):
    """sha256:... of an image tag, or None."""
    try:
        found = ecr.describe_images(repositoryName=repository, imageIds=[{"imageTag": tag}])["imageDetails"]
    except Exception as exc:
        if error_code(exc) in ("ImageNotFoundException", "RepositoryNotFoundException"):
            return None
        raise
    return found[0]["imageDigest"] if found else None


def newest_processing_digest(ecr, repository):
    """The newest image whose first tag starts with processing-: what the monitoring job runs."""
    images = []
    for page in ecr.get_paginator("describe_images").paginate(repositoryName=repository):
        images += [i for i in page["imageDetails"] if i.get("imageTags") and i["imageTags"][0].startswith("processing-")]
    if not images:
        raise Stop("no processing image in the ECR repository of core: run make start")
    return max(images, key=lambda i: i["imagePushedAt"])["imageDigest"]


def has_target(makefile, target):
    path = Path(makefile)
    return path.is_file() and re.search(rf"^{re.escape(target)}:", path.read_text(encoding="utf-8"), re.M) is not None


def s3_exists(s3, bucket, key):
    try:
        s3.head_object(Bucket=bucket, Key=key)
        return True
    except Exception as exc:
        if error_code(exc) in ("404", "NoSuchKey", "NotFound"):
            return False
        raise


def train_stats_uri(aws, data_bucket, env, jobs_json, explicit=""):
    """Where train_stats.json of the baseline is, in this order:
    1. TRAIN_STATS_URI (explicit), 2. the features runs of homework 2 (evidence/jobs.json),
    3. the reference set of the course, copied into your data bucket (a read of the reference, a write of one small file)."""
    s3 = aws.s3
    wanted = f"s3://{data_bucket}/features/"
    if explicit:
        if not (explicit.startswith(wanted) and explicit.endswith("/train_stats.json")):
            raise Stop(f"TRAIN_STATS_URI must be {wanted}<version>/train_stats.json")
        return explicit
    if Path(jobs_json).is_file():
        jobs = json.loads(Path(jobs_json).read_text(encoding="utf-8"))
        for item in reversed(jobs.get("features", [])):
            uri = str(item.get("features_uri", "")).rstrip("/")
            if uri.startswith(wanted) and s3_exists(s3, data_bucket, uri[len(f"s3://{data_bucket}/"):] + "/train_stats.json"):
                return uri + "/train_stats.json"
    account = aws.sts.get_caller_identity()["Account"]
    ref_bucket, ref_prefix = f"tlc-platform-mlflow-{account}", "reference/t05/data/features/"
    try:
        found = s3.list_objects_v2(Bucket=ref_bucket, Prefix=ref_prefix, Delimiter="/").get("CommonPrefixes", [])
    except Exception as exc:
        raise Stop(f"no train_stats.json: set TRAIN_STATS_URI, or ask the teacher about the reference set ({error_code(exc) or exc})")
    versions = sorted(p["Prefix"][len(ref_prefix):].strip("/") for p in found)
    if not versions:
        raise Stop("no train_stats.json: the reference set of the course has no features; set TRAIN_STATS_URI or ask the teacher")
    version = versions[-1]
    target = f"features/{version}/train_stats.json"
    if not s3_exists(s3, data_bucket, target):
        s3.copy_object(Bucket=data_bucket, Key=target, CopySource={"Bucket": ref_bucket, "Key": f"{ref_prefix}{version}/train_stats.json"})
    return f"s3://{data_bucket}/{target}"


def check_train_stats(s3, uri):
    """The baseline must hold numeric.pair_median_distance.q50: the drift signal reads it."""
    bucket, key = uri[len("s3://"):].split("/", 1)
    stats = json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
    try:
        stats["numeric"]["pair_median_distance"]["q50"]
    except KeyError:
        raise Stop(f"{uri} has no numeric.pair_median_distance.q50: it is not the baseline of the Topic 4 features")

