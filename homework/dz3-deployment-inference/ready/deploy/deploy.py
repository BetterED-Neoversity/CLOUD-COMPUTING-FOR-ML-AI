"""Deploy an Approved version of the model package group to the serverless endpoint (homework 3, step 1).

    python deploy/deploy.py                          the newest Approved version of name("eta")
    python deploy/deploy.py --arn <model package ARN> a given version (it must be Approved)

It refuses a version that is not Approved or whose model.tar.gz does not match package_sha256, then creates
or updates the endpoint, waits for InService, sends one request and writes evidence/deploy.json.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
# tlc_prep (naming): the copy of the course library in this folder
sys.path.insert(0, str(HERE.parent / "tlc-prep" / "src"))
from tlc_prep.naming import course_tags, name  # noqa: E402

BUSY = {"Creating", "Updating", "SystemUpdating", "RollingBack", "Deleting"}
# one trip of 24 December 2024, the 13 features of Topic 4
SMOKE = {"instances": [{"pu_location_id": 74, "do_location_id": 75, "pickup_hour": 8, "day_of_week": 2,
                        "is_weekend": False, "is_rush_hour": True, "is_airport_trip": False, "pair_median_distance": 1.39,
                        "pair_trips": 4028, "pair_hour_median_speed": 9.8, "pair_hour_trips": 41, "pu_borough": "Manhattan",
                        "do_borough": "Manhattan"}]}


class Refused(SystemExit):
    """The script stops with a reason a student can read, and a non-zero exit code."""


def find_version(sm, group, arn=None):
    """DescribeModelPackage of the given ARN, or of the newest Approved version of the group."""
    if arn is None:
        found = sm.list_model_packages(ModelPackageGroupName=group, ModelApprovalStatus="Approved",
                                       SortBy="CreationTime", SortOrder="Descending", MaxResults=1)
        if not found["ModelPackageSummaryList"]:
            raise Refused(f"no Approved version in {group}: make start creates and approves one (make versions lists them)")
        arn = found["ModelPackageSummaryList"][0]["ModelPackageArn"]
    return sm.describe_model_package(ModelPackageName=arn)


def check_approved(package):
    # TODO(A): refuse (raise Refused) a version whose ModelApprovalStatus is not "Approved"; the message starts with
    # "<ARN> is <status>:" (step 1 of the homework looks for "<ARN> is PendingManualApproval:" in evidence/refused.txt)
    raise NotImplementedError("TODO(A) of homework 3: see the comment above")


def check_sha256(s3, package):
    """SHA256 of the package model.tar.gz in S3 must equal package_sha256 of its metadata."""
    expected = package.get("CustomerMetadataProperties", {}).get("package_sha256")
    if not expected:
        raise Refused(f"{package['ModelPackageArn']} has no package_sha256 in its metadata: register it with make start (steps/register.py)")
    url = package["InferenceSpecification"]["Containers"][0]["ModelDataUrl"]
    bucket, key = url.removeprefix("s3://").split("/", 1)
    digest = hashlib.sha256()
    for chunk in s3.get_object(Bucket=bucket, Key=key)["Body"].iter_chunks(1024 * 1024):
        digest.update(chunk)
    if digest.hexdigest() != expected:
        raise Refused(f"SHA256 of {url} is {digest.hexdigest()}, the registry says {expected}: the artifact changed")
    return expected


def served_arn(sm, endpoint):
    """(status, model package ARN served now) of an existing endpoint, or (None, None)."""
    try:
        described = sm.describe_endpoint(EndpointName=endpoint)
    except sm.exceptions.ClientError as exc:
        if "Could not find endpoint" in str(exc):
            return None, None
        raise
    config = sm.describe_endpoint_config(EndpointConfigName=described["EndpointConfigName"])
    model = sm.describe_model(ModelName=config["ProductionVariants"][0]["ModelName"])
    container = model.get("PrimaryContainer") or model["Containers"][0]
    return described["EndpointStatus"], container.get("ModelPackageName")


def deploy(sm, s3, runtime, *, group, endpoint, role, memory, concurrency, arn=None, variant="AllTraffic",
           arn_env=True, wait=True, stamp=None):
    package = find_version(sm, group, arn)
    arn = package["ModelPackageArn"]
    check_approved(package)
    package_sha = check_sha256(s3, package)

    status, previous = served_arn(sm, endpoint)
    if status in BUSY:
        raise Refused(f"{endpoint} is {status}: wait until it is InService and run again")
    if status == "Failed":
        # a Failed endpoint cannot be updated: say why it failed and how to start over
        reason = sm.describe_endpoint(EndpointName=endpoint).get("FailureReason", "no reason given")
        raise Refused(f"{endpoint} is Failed ({reason}): delete it with `aws sagemaker delete-endpoint --endpoint-name {endpoint}` "
                      f"and run make deploy again; the container log is in /aws/sagemaker/Endpoints/{endpoint}")
    if previous == arn:
        return {"status": "already served", "endpoint": endpoint, "model_package_arn": arn}

    version = arn.rsplit("/", 1)[-1]
    stamp = stamp or time.strftime("%Y%m%d%H%M%S", time.gmtime())
    model_name = config_name = name(f"eta-v{version}-{stamp}")
    tags = course_tags("serve")
    container = {"ModelPackageName": arn}
    if arn_env:
        # the container echoes it into every answer, and the front writes it into each line of the prediction log
        env = dict(package["InferenceSpecification"]["Containers"][0].get("Environment", {}))
        container["Environment"] = {**env, "TLC_MODEL_PACKAGE_ARN": arn}
    sm.create_model(ModelName=model_name, ExecutionRoleArn=role, PrimaryContainer=container, Tags=tags)
    sm.create_endpoint_config(EndpointConfigName=config_name, Tags=tags, ProductionVariants=[{
        "VariantName": variant, "ModelName": model_name,
        "ServerlessConfig": {"MemorySizeInMB": memory, "MaxConcurrency": concurrency}}])
    if status is None:
        sm.create_endpoint(EndpointName=endpoint, EndpointConfigName=config_name, Tags=tags)
    else:
        sm.update_endpoint(EndpointName=endpoint, EndpointConfigName=config_name)

    result = {"status": "deploying", "endpoint": endpoint, "endpoint_config": config_name, "model": model_name,
              "variant": variant, "model_package_arn": arn, "previous_model_package_arn": previous or "none",
              "package_sha256": package_sha, "approval": package["ModelApprovalStatus"],
              "serverless": {"memory_mb": memory, "max_concurrency": concurrency},
              "started_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    if not wait:
        return result
    started = time.time()
    sm.get_waiter("endpoint_in_service").wait(EndpointName=endpoint, WaiterConfig={"Delay": 15, "MaxAttempts": 60})
    result["seconds_to_in_service"] = round(time.time() - started)
    response = runtime.invoke_endpoint(EndpointName=endpoint, ContentType="application/json",
                                       Accept="application/json", Body=json.dumps(SMOKE).encode())
    result["smoke"] = json.loads(response["Body"].read())
    result["status"] = "deployed"
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--arn", default=None, help="model package ARN; default: the newest Approved version")
    p.add_argument("--group", default=None, help='default: name("eta")')
    p.add_argument("--endpoint", default=None, help='default: name("eta")')
    p.add_argument("--role", default=os.environ.get("JOB_ROLE_ARN"), help="execution role of the model (core role)")
    p.add_argument("--memory", type=int, default=2048, help="MemorySizeInMB: 1024-6144 in steps of 1024")
    p.add_argument("--max-concurrency", type=int, default=5)
    p.add_argument("--no-arn-env", action="store_true", help="do not pass TLC_MODEL_PACKAGE_ARN to the container")
    p.add_argument("--evidence", default="evidence/deploy.json")
    a = p.parse_args(argv)
    if not a.role:
        p.error("--role or JOB_ROLE_ARN (make env prints it)")
    import boto3

    result = deploy(boto3.client("sagemaker"), boto3.client("s3"), boto3.client("sagemaker-runtime"),
                    group=a.group or name("eta"), endpoint=a.endpoint or name("eta"), role=a.role, memory=a.memory,
                    concurrency=a.max_concurrency, arn=a.arn, arn_env=not a.no_arn_env)
    Path(a.evidence).parent.mkdir(parents=True, exist_ok=True)
    if result["status"] == "already served":
        # keep the full record of the deploy that put this version there; write this short one only when
        # there is none for this version (a new clone, or another tool switched the endpoint)
        old = json.loads(Path(a.evidence).read_text(encoding="utf-8")) if Path(a.evidence).exists() else {}
        if old.get("model_package_arn") != result["model_package_arn"]:
            Path(a.evidence).write_text(json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8")
        print(json.dumps(result, indent=2, default=str))
        return
    Path(a.evidence).write_text(json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8")
    # every deploy, the first one included: deploy.json shows only the latest
    with open(Path(a.evidence).with_name("deploy_history.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(result, default=str) + "\n")
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
