"""The tuning job and the model package: valid API requests, built offline.

No AWS call: the network is blocked, uploads are replaced; CreateHyperParameterTuningJob is
captured and validated against botocore's API model, CreateModelPackage goes to a Stubber.
"""
import importlib.util
import socket

import pytest

pytestmark = pytest.mark.skipif(importlib.util.find_spec("sagemaker") is None, reason="sagemaker SDK is not installed")
ROLE = "arn:aws:iam::111122223333:role/tlc-sagemaker-job"
IMAGE = "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep@sha256:" + "a" * 64
MODELS, DATA = "tlc-models-student-12345", "tlc-data-student-12345"


@pytest.fixture
def session(monkeypatch):
    def no_network(*args, **kwargs):
        raise RuntimeError("a test tried to reach the network")
    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setenv("TLC_OWNER", "student")
    monkeypatch.setenv("TLC_NAME_PREFIX", "tlc")  # the course account exports tlc-<nick>; names are checked for tlc
    monkeypatch.setenv("AWS_CONFIG_FILE", "/dev/null")
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", "/dev/null")
    monkeypatch.delenv("AWS_PROFILE", raising=False)  # a profile of the course account is not in /dev/null
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")  # sagemaker.serve creates a client on import
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    import boto3
    from steps import common
    boto = boto3.Session(region_name="us-east-1", aws_access_key_id="testing", aws_secret_access_key="testing")
    s = common.sdk_session(MODELS, boto)
    s._default_bucket = MODELS
    s.upload_data = lambda path, bucket, key_prefix, extra_args=None: f"s3://{bucket}/{key_prefix}"
    return s


def api_shape(session, operation):
    return session.boto_session.client("sagemaker").meta.service_model.operation_model(operation).input_shape


def test_tuning_job_request(session, monkeypatch, tmp_path):
    from botocore.validate import ParamValidator
    from sagemaker.core.resources import HyperParameterTuningJob
    from sagemaker.core.utils.utils import serialize
    from steps import tune
    sent = {}

    def capture(**kwargs):
        sent.update(kwargs)
        raise SystemExit("captured")
    monkeypatch.setattr(HyperParameterTuningJob, "create", staticmethod(capture))
    monkeypatch.setattr("boto3.s3.inject.upload_file", lambda *a, **k: None)  # the tuner uploads sourcedir.tar.gz itself
    (tmp_path / "train_tracked.py").write_text("")
    trainer = tune.build_trainer(ROLE, IMAGE, session, MODELS, {"MLFLOW_TRACKING_URI": "arn:aws:sagemaker:us-east-1:111122223333:mlflow-app/app-x"}, tmp_path)
    tuner = tune.build_tuner(trainer)
    channels = tune.trial_inputs(trainer, f"s3://{DATA}/features/f1/", tmp_path)
    with pytest.raises(SystemExit, match="captured"):
        tuner.tune(inputs=channels, wait=False)
    request = {"HyperParameterTuningJobName": sent["hyper_parameter_tuning_job_name"],
               "HyperParameterTuningJobConfig": serialize(sent["hyper_parameter_tuning_job_config"]),
               "TrainingJobDefinition": serialize(sent["training_job_definition"]),
               "Tags": serialize(sent["tags"])}
    report = ParamValidator().validate(request, api_shape(session, "CreateHyperParameterTuningJob"))
    assert not report.has_errors(), report.generate_report()
    config, definition = request["HyperParameterTuningJobConfig"], request["TrainingJobDefinition"]
    assert config["Strategy"] == "Bayesian"
    assert config["ResourceLimits"]["MaxNumberOfTrainingJobs"] == 4
    assert config["ResourceLimits"]["MaxParallelTrainingJobs"] == 1, "one trial at a time: the Spot quota is shared"
    assert config["HyperParameterTuningJobObjective"] == {"Type": "Minimize", "MetricName": "valid_mae"}
    assert set(config["ParameterRanges"]["ContinuousParameterRanges"][0].values()) >= {"learning-rate"}
    assert definition["EnableManagedSpotTraining"] is True
    assert definition["StoppingCondition"] == {"MaxRuntimeInSeconds": 600, "MaxWaitTimeInSeconds": 1200}
    assert config["ResourceLimits"]["MaxRuntimeInSeconds"] == 1800
    assert definition["ResourceConfig"]["InstanceType"] == "ml.m5.large"
    assert definition["AlgorithmSpecification"]["MetricDefinitions"] == [{"Name": "valid_mae", "Regex": "valid_mae=([0-9.]+);"}]
    assert definition["StaticHyperParameters"]["max-iter"] == "300"
    assert {"train", "valid", "code"} <= {c["ChannelName"] for c in definition["InputDataConfig"]}, \
        "without the code channel every trial stops at cd /opt/ml/input/data/code"
    assert "learning-rate" not in definition["StaticHyperParameters"], "a tuned parameter must not be static"
    assert definition["Environment"]["MLFLOW_TRACKING_URI"].startswith("arn:aws:sagemaker")
    assert "CheckpointConfig" not in definition, "SDK 3.25.0 passes no checkpoint config to trials"
    assert {t["Key"]: t["Value"] for t in request["Tags"]} == {"course": "cloud-ml", "component": "tune", "owner": "student"}
    assert len(request["HyperParameterTuningJobName"]) <= 32
    assert request["HyperParameterTuningJobName"].startswith("tlc-tune")


def test_model_package_request(session, monkeypatch):
    from botocore.stub import Stubber
    from steps import register
    sent = {}
    session.sagemaker_client.meta.events.register("provide-client-params.sagemaker.CreateModelPackage",
                                                  lambda params, **kw: sent.update(params))
    stub = Stubber(session.sagemaker_client)
    stub.add_response("create_model_package", {"ModelPackageArn": "arn:aws:sagemaker:us-east-1:111122223333:model-package/tlc-eta/1"})
    stub.activate()
    monkeypatch.setattr(register, "git_commit", lambda: "0123abc")
    package = {"hyperparameters": {"learning-rate": "0.07", "max-leaf-nodes": "63", "max-iter": 300},
               "model_sha256": "b" * 64, "package_sha256": "c" * 64, "training_job_name": "tlc-trial-001",
               "package_uri": f"s3://{MODELS}/registry/tlc-trial-001/model.tar.gz", "mlflow_run_id": "d" * 32,
               "training_image": IMAGE}
    features = {"features_version": "f-test", "manifests": [{"key": "curated/manifests/green/green-2024q4.json"}]}
    props = register.metadata(package, {"verdict": "pass"}, features)
    builder = register.build_builder(IMAGE, package["package_uri"], ROLE, session)
    arn = register.register(builder, "arn:aws:sagemaker:us-east-1:111122223333:model-package-group/tlc-eta", f"s3://{MODELS}/tuning/tlc-trial-001/evaluation.json", props, "candidate")
    stub.assert_no_pending_responses()
    assert arn.endswith("tlc-eta/1")
    assert sent["ModelApprovalStatus"] == "PendingManualApproval"
    container = sent["InferenceSpecification"]["Containers"][0]
    assert container["Image"] == IMAGE and container["ModelDataUrl"] == package["package_uri"]
    assert container["Environment"]["TLC_MODEL_FILE"] == "model.skops"
    assert sent["ModelMetrics"]["ModelQuality"]["Statistics"]["S3Uri"].endswith("evaluation.json")
    meta = sent["CustomerMetadataProperties"]
    assert dict(pair.split("=", 1) for pair in meta["hyperparameters"].split())["learning-rate"] == "0.07"
    assert "{" not in meta["hyperparameters"], "kv is the default: the API pattern has no braces"
    assert meta["dataset_manifest"] == "curated/manifests/green/green-2024q4.json"
    assert {"model_sha256", "code_commit", "image_digest", "training_job_name"} <= set(meta)
    assert "Tags" not in sent, "versions take the tags of the group"
    assert sent["ModelPackageGroupName"].startswith("arn:"), "no search, no group created by the SDK"


def test_dataset_manifest_value_fits_the_api_pattern():
    """One key stays a key; several keys are separated by spaces, never a JSON list."""
    from steps import register
    from steps.common import dataset_manifest_value
    one = dataset_manifest_value({"manifests": [{"key": "curated/manifests/green/a.json"}]})
    two = dataset_manifest_value({"manifests": [{"key": "curated/manifests/green/a.json"}, {"key": "curated/manifests/green/b.json"}]})
    assert one == "curated/manifests/green/a.json"
    assert two == "curated/manifests/green/a.json curated/manifests/green/b.json"
    assert register.check_metadata({"dataset_manifest": one})[1] == [] and register.check_metadata({"dataset_manifest": two})[1] == []


def test_metadata_pattern_of_the_api():
    """The botocore model limits values to letters, digits, spaces and _.:/=+-@: JSON has { } " ,."""
    from steps import register
    assert register.check_metadata({"hyperparameters": register.encode_hyperparameters({"a": 1}, "kv")}) == ([], [])
    errors, warnings = register.check_metadata({"hyperparameters": register.encode_hyperparameters({"a": 1}, "json")})
    assert errors == [] and warnings, "JSON is sent, with a warning: the service decides"
    assert register.check_metadata({"x": "a" * 257})[0], "longer than 256 is refused before the call"


def test_short_run_and_caps():
    """make tune TRIALS=2: one wave; every trial and the whole tuning job are capped in time."""
    from steps import tune
    from steps.common import CONFIG
    assert CONFIG["trial"]["max_runtime_s"] <= 600 and CONFIG["trial"]["max_wait_s"] > CONFIG["trial"]["max_runtime_s"]
    assert CONFIG["tuning"]["max_runtime_s"] <= 1800
    ceiling = CONFIG["tuning"]["max_jobs"] * CONFIG["trial"]["max_runtime_s"] * CONFIG["prices_usd_per_hour"]["ml.m5.large"] / 3600
    assert round(ceiling, 3) == 0.077
    assert callable(tune.build_tuner)
