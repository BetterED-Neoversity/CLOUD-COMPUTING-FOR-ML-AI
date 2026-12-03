"""The launchers build valid SageMaker API requests: checked offline with botocore's API model.

No AWS call is made: the network is blocked, uploads are replaced, CreateProcessingJob goes to a
botocore Stubber and the CreateTrainingJob request is validated against the API model.
Skipped when the SageMaker Python SDK is not installed.
"""
import importlib.util
import socket
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(importlib.util.find_spec("sagemaker") is None, reason="sagemaker SDK is not installed")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ROLE = "arn:aws:iam::111122223333:role/tlc-sagemaker-job"
IMAGE = "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep@sha256:" + "a" * 64
MODELS, DATA = "tlc-models-student-12345", "tlc-data-student-12345"


@pytest.fixture
def session(monkeypatch):
    def no_network(*args, **kwargs):
        raise RuntimeError("a test tried to reach the network")
    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setenv("TLC_OWNER", "student")
    monkeypatch.setenv("AWS_CONFIG_FILE", "/dev/null")
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", "/dev/null")
    for name in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE"):  # a profile of the course account would not be found
        monkeypatch.delenv(name, raising=False)
    import boto3
    from launch import common
    boto = boto3.Session(region_name="us-east-1", aws_access_key_id="testing", aws_secret_access_key="testing")
    s = common.sdk_session(MODELS, boto)
    s._default_bucket = MODELS  # the SDK would otherwise check the bucket in S3
    s.upload_data = lambda path, bucket, key_prefix, extra_args=None: f"s3://{bucket}/{key_prefix}"
    return s


def test_features_job_request(session, monkeypatch):
    from botocore.stub import Stubber
    from launch import features as lf
    from sagemaker.core.resources import ProcessingJob
    # newer sagemaker-core describes the job right after creating it, on a client of its own
    monkeypatch.setattr(ProcessingJob, "refresh", lambda self: self)
    sent = {}
    session.sagemaker_client.meta.events.register("provide-client-params.sagemaker.CreateProcessingJob",
                                                  lambda params, **kw: sent.update(params))
    stub = Stubber(session.sagemaker_client)
    stub.add_response("create_processing_job", {"ProcessingJobArn": "arn:aws:sagemaker:us-east-1:111122223333:processing-job/x"})
    stub.activate()
    # names and version ids as long as in the course account: each argument must stay within 256 characters
    manifests = [{"key": f"curated/manifests/green/{v}.json", "version_id": "rBbPiUJSN.evWBzPT_TcQyqLkVDv7mxt",
                  "dataset_version": v, "curated_uri": f"s3://{DATA}/curated/{v}/", "months": []}
                 for v in ("green-2024q4-20261026t162426z", "green-2025-01-v2")]
    processor = lf.build_processor(ROLE, IMAGE, session)
    processor.run(code=f"s3://{MODELS}/code/features.py", inputs=lf.build_inputs(DATA, manifests),
                  outputs=[lf.s3_output("features", f"s3://{DATA}/features/f1/", "/opt/ml/processing/output/features")],
                  arguments=lf.build_arguments("f1", manifests), wait=False, logs=False)
    stub.assert_no_pending_responses()  # the Stubber has validated the request against the API model
    assert sent["ProcessingResources"]["ClusterConfig"]["InstanceType"].startswith("ml.t3.")
    assert sent["AppSpecification"]["ImageUri"].split("@")[1].startswith("sha256:"), "image by digest"
    assert {t["Key"]: t["Value"] for t in sent["Tags"]} == {"course": "cloud-ml", "component": "prep", "owner": "student"}
    assert "2025-01-24" in sent["AppSpecification"]["ContainerArguments"]
    assert max(map(len, sent["AppSpecification"]["ContainerArguments"])) <= 256, "SageMaker takes 256 characters per argument"
    assert sent["AppSpecification"]["ContainerArguments"].count("--manifest-ref") == 2


def test_training_job_request(session):
    from botocore.validate import ParamValidator
    from launch import train as lt
    where = lt.locations(MODELS, "run1-test")
    trainer = lt.build_trainer(ROLE, IMAGE, session, {"max-iter": 300}, where)
    trainer._resolve_staging_bucket = lambda: (MODELS, None)
    channels = [lt.channel("train", f"s3://{DATA}/features/f1/train/", "FastFile")]
    request = trainer._create_training_job_args(input_data_config=channels, boto3=True)
    # sagemaker-train before 1.27 keeps tags as key/value in this request form (the one PipelineSession
    # uses); later versions send Key/Value as the API does. Normalise before validating.
    tags = {t.get("Key", t.get("key")): t.get("Value", t.get("value")) for t in request.pop("Tags")}
    model = session.boto_session.client("sagemaker").meta.service_model.operation_model("CreateTrainingJob").input_shape
    report = ParamValidator().validate(request, model)
    assert not report.has_errors(), report.generate_report()
    assert request["EnableManagedSpotTraining"] is True
    stop = request["StoppingCondition"]
    assert stop["MaxWaitTimeInSeconds"] > stop["MaxRuntimeInSeconds"]
    assert request["ResourceConfig"]["InstanceType"] == "ml.m5.large"
    assert request["CheckpointConfig"] == {"S3Uri": f"s3://{MODELS}/run1-test/checkpoints/", "LocalPath": "/opt/ml/checkpoints"}
    assert request["OutputDataConfig"]["S3OutputPath"] == f"s3://{MODELS}/run1-test/"
    assert request["AlgorithmSpecification"]["MetricDefinitions"][0]["Name"] == "valid_mae"
    assert next(c for c in request["InputDataConfig"] if c["ChannelName"] == "train")["InputMode"] == "FastFile"
    assert all(c["DataSource"]["S3DataSource"]["S3Uri"].split("/")[2] in (MODELS, DATA) for c in request["InputDataConfig"]), \
        "no sagemaker-<region>-<account> bucket"
    assert tags == {"course": "cloud-ml", "component": "train", "owner": "student"}
    assert request["Environment"]["TLC_IMAGE_URI"] == IMAGE, "metadata.json of the model records the image digest"


def test_evaluation_arguments_stay_within_the_limit_of_sagemaker():
    """Model, image and manifests go into the context file; every argument stays within 256 characters."""
    from launch import evaluate as le
    args = le.build_arguments(0.000831)
    assert max(map(len, args)) <= 256
    assert args[args.index("--context-file") + 1] == "/opt/ml/processing/input/context/context.json"

