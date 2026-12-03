"""The prepared incident of homework 4, step 8: a configuration change that breaks the endpoint.

    python3 incident/break_endpoint.py --endpoint tlc-eta --models-bucket tlc-models-<owner>-<n>

It copies the model of the endpoint's current configuration, points the copy at a broken
model.tar.gz (a text file in place of model.joblib), creates a new endpoint configuration with
it and calls UpdateEndpoint. CloudTrail records CreateModel, CreateEndpointConfig and
UpdateEndpoint with your identity: that is what the investigation finds. Every new resource
carries course / component = incident / owner and the name <endpoint>-broken-<time>; `make down`
deletes them. The rollback is the CD path of Topic 7 (`make rollback`), not this script.
"""
import argparse
import io
import os
import tarfile
import time

COMPONENT = "incident"


def broken_archive():
    """model.tar.gz whose model.joblib is plain text: the container cannot load it."""
    payload = b"this is not a joblib file: the incident of homework 4\n"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        info = tarfile.TarInfo("model.joblib")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
    return buf.getvalue()


def tags():
    owner = os.environ.get("TLC_OWNER")
    if not owner:
        raise SystemExit("set TLC_OWNER to your nick, the value of the tag owner")
    return [{"Key": "course", "Value": "cloud-ml"}, {"Key": "component", "Value": COMPONENT}, {"Key": "owner", "Value": owner}]


def container_of(sm, model_name):
    """Image and environment of the model; a model deployed from a model package reads them from the package."""
    model = sm.describe_model(ModelName=model_name)
    container = model.get("PrimaryContainer") or model["Containers"][0]
    if "ModelPackageName" in container:
        package = sm.describe_model_package(ModelPackageName=container["ModelPackageName"])
        spec = package["InferenceSpecification"]["Containers"][0]
        container = {"Image": spec["Image"], "Environment": spec.get("Environment", {})}
    return {"Image": container["Image"], "Environment": container.get("Environment", {})}, model["ExecutionRoleArn"]


def break_endpoint(sm, s3, endpoint, models_bucket, suffix=None):
    suffix = suffix or time.strftime("%Y%m%d%H%M%S")
    name = f"{endpoint}-broken-{suffix}"
    current = sm.describe_endpoint(EndpointName=endpoint)["EndpointConfigName"]
    config = sm.describe_endpoint_config(EndpointConfigName=current)
    variant = dict(config["ProductionVariants"][0])
    container, role = container_of(sm, variant["ModelName"])

    key = f"incident/{name}/model.tar.gz"
    s3.put_object(Bucket=models_bucket, Key=key, Body=broken_archive())
    container["ModelDataUrl"] = f"s3://{models_bucket}/{key}"
    sm.create_model(ModelName=name, PrimaryContainer=container, ExecutionRoleArn=role, Tags=tags())

    variant["ModelName"] = name
    for field in ("CurrentWeight", "DesiredWeight", "CurrentInstanceCount", "DesiredInstanceCount",
                  "CurrentServerlessConfig", "DesiredServerlessConfig", "DeployedImages"):
        variant.pop(field, None)
    sm.create_endpoint_config(EndpointConfigName=name, ProductionVariants=[variant], Tags=tags())
    sm.update_endpoint(EndpointName=endpoint, EndpointConfigName=name)
    return {"endpoint": endpoint, "previous_config": current, "broken_config": name, "model_data": container["ModelDataUrl"]}


def main(argv=None, sm=None, s3=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--endpoint", required=True)
    p.add_argument("--models-bucket", required=True)
    a = p.parse_args(argv)
    if sm is None or s3 is None:
        import boto3

        sm, s3 = boto3.client("sagemaker"), boto3.client("s3")
    result = break_endpoint(sm, s3, a.endpoint, a.models_bucket)
    for k, v in result.items():
        print(f"{k}: {v}")
    print("now find the request_id of a failed call, the reason in the logs and UpdateEndpoint in CloudTrail")
    return result


if __name__ == "__main__":
    main()
