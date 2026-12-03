"""The pipeline eta-train, SageMaker Python SDK v3 (pinned in requirements of the course).

    BuildTrainset -> IsNewTrainset? -> Features -> Train (Spot) -> Evaluate -> Gate? -> Register | GateFailed

build_pipeline(config, session, code_version) returns a Pipeline object; nothing is
created until upsert(). The config is the JSON that `make config` writes from the
outputs of the stacks and from v1 in the registry (eta_train/config.py).
"""
import os

# The SDK checks the job role with iam:SimulatePrincipalPolicy before it builds a step.
# The course account may not allow that call, and it does not see a permissions boundary.
os.environ.setdefault("SAGEMAKER_VALIDATE_ROLE", "false")

from sagemaker.core.model_metrics import MetricsSource, ModelMetrics
from sagemaker.core.processing import ScriptProcessor
from sagemaker.core.shapes import ProcessingInput, ProcessingOutput, ProcessingS3Input, ProcessingS3Output
from sagemaker.core.training.configs import CheckpointConfig, Compute, InputData, SourceCode, StoppingCondition
from sagemaker.core.shapes import OutputDataConfig, Tag
from sagemaker.core.workflow.conditions import ConditionEquals, ConditionLessThanOrEqualTo
from sagemaker.core.workflow.execution_variables import ExecutionVariables
from sagemaker.core.workflow.functions import Join, JsonGet
from sagemaker.core.workflow.parameters import ParameterFloat, ParameterInteger, ParameterString
from sagemaker.core.workflow.properties import PropertyFile
from sagemaker.mlops.workflow import (
    CacheConfig,
    ConditionStep,
    FailStep,
    ModelStep,
    Pipeline,
    ProcessingStep,
    SageMakerJobExceptionTypeEnum,
    SageMakerJobStepRetryPolicy,
    TrainingStep,
)
from sagemaker.serve.model_builder import ModelBuilder

HERE = os.path.dirname(os.path.abspath(__file__))
STEPS = os.path.join(os.path.dirname(HERE), "steps")
IN = "/opt/ml/processing/input"
OUT = "/opt/ml/processing/output"
# Cached steps are reused for 30 days, and only after a successful run.
CACHE = CacheConfig(enable_caching=True, expire_after="P30D")


def tags(config, component):
    return [
        {"Key": "course", "Value": "cloud-ml"},
        {"Key": "component", "Value": component},
        {"Key": "owner", "Value": config["owner"]},
    ]


def parameters(config):
    return {
        "new_month": ParameterString("NewMonthManifest", default_value="validated/manifests/green/2025-01.json"),
        "window_months": ParameterInteger("WindowMonths", default_value=3),
        "train_from": ParameterString("TrainFrom", default_value=""),
        "test_to": ParameterString("TestTo", default_value=""),
        "mae_threshold": ParameterFloat("MaeThreshold", default_value=float(config["mae_threshold"])),
        "train_instance": ParameterString("TrainInstanceType", default_value="ml.m5.large"),
        # empty for events; a deliberate rerun of the same set passes a new tag (a new marker)
        "run_tag": ParameterString("RunTag", default_value=""),
    }


def processor(config, session, name, component, image_uri=None):
    return ScriptProcessor(
        role=config["job_role_arn"],
        image_uri=image_uri or config["processing_image_uri"],
        command=["python3"],
        instance_count=1,
        instance_type="ml.t3.medium",
        max_runtime_in_seconds=1800,
        base_job_name=f"{config['name_prefix']}-{name}",
        sagemaker_session=session,
        tags=tags(config, component),
    )


def build_pipeline(config, session, code_version="local"):
    p = parameters(config)
    data = f"s3://{config['data_bucket']}"
    run_prefix = Join(on="/", values=[f"s3://{config['models_bucket']}/pipelines/eta-train/runs",
                                      ExecutionVariables.PIPELINE_EXECUTION_ID])
    # Every job step waits and retries when the shared account is busy: the cohort shares one quota.
    retry = [SageMakerJobStepRetryPolicy(
        exception_types=[SageMakerJobExceptionTypeEnum.CAPACITY_ERROR, SageMakerJobExceptionTypeEnum.RESOURCE_LIMIT],
        interval_seconds=60, backoff_rate=2.0, max_attempts=5)]

    # 1. Training-set manifest and the guard against a duplicate event. No cache: it decides.
    trainset_file = PropertyFile(name="Trainset", output_name="trainset", path="trainset.json")
    build = ProcessingStep(
        "BuildTrainset",
        step_args=processor(config, session, "build-trainset", "prep").run(
            code=os.path.join(STEPS, "build_trainset.py"),
            arguments=[
                "--bucket", config["data_bucket"],
                "--new-month-manifest", p["new_month"],
                "--window-months", p["window_months"].to_string(),
                # CreateProcessingJob rejects an empty argument, so an optional parameter goes as one
                # "--name=value" string, which argparse reads as "" when the parameter is not set
                Join(on="", values=["--train-from=", p["train_from"]]),
                Join(on="", values=["--test-to=", p["test_to"]]),
                "--code-version", code_version,
                Join(on="", values=["--run-tag=", p["run_tag"]]),
                "--execution-arn", ExecutionVariables.PIPELINE_EXECUTION_ARN,
            ],
            outputs=[ProcessingOutput(output_name="trainset", s3_output=ProcessingS3Output(
                s3_uri=Join(on="/", values=[run_prefix, "trainset"]), local_path=f"{OUT}/trainset", s3_upload_mode="EndOfJob"))],
        ),
        property_files=[trainset_file],
        retry_policies=retry,
    )
    # The cache key of a processing step includes its inputs, not its outputs. Reading the set from
    # the per-execution output above would change the key of Features every time; the copy under
    # the id of the set does not.
    trainset_id = JsonGet(step_name=build.name, property_file=trainset_file, json_path="trainset_id")
    trainset_uri = Join(on="", values=[f"{data}/training-sets/green/", trainset_id, ".json"])

    # 2. Features: the job of Topic 4 on the window of the training-set manifest.
    # It reads the validated files of the months from one input and writes train/, valid/,
    # test/ and train_stats.json into one output.
    trainset_path = Join(on="", values=[f"{IN}/trainset/", trainset_id, ".json"])
    features = ProcessingStep(
        "Features",
        step_args=processor(config, session, "features", "prep").run(
            code=os.path.join(config["jobs_dir"], "features.py"),
            inputs=[
                _input("trainset", trainset_uri, f"{IN}/trainset"),
                _input("validated", f"{data}/validated/green/", f"{IN}/validated"),
                _input("zones", f"{data}/raw/taxi_zone_lookup.csv", f"{IN}/zones"),
            ],
            outputs=[_output("features", run_prefix, f"{OUT}/features")],
            # --holdout-from none: the pipeline runs after the replay of Topic 6, so 25-31 January may be
            # valid or train data (the third window of the lesson has them as valid); the test window is
            # bounded by TestTo, not by the holdout.
            arguments=["--trainset", trainset_path, "--validated-dir", f"{IN}/validated",
                       "--zones", f"{IN}/zones/taxi_zone_lookup.csv", "--holdout-from", "none", "--out", f"{OUT}/features"],
        ),
        cache_config=CACHE,
        retry_policies=retry,
    )
    features_uri = features.properties.ProcessingOutputConfig.Outputs["features"].S3Output.S3Uri

    # 3. Training on Managed Spot with checkpoints (Topic 4).
    # A checkpoint belongs to one set and one version of the code. With one prefix for every execution,
    # the next training resumes from the last one's final model and trains nothing. Not the execution id:
    # CheckpointConfig is in the cache key of Train, and a repeat with a new RunTag takes Train from the cache.
    checkpoints = Join(on="", values=[f"s3://{config['models_bucket']}/pipelines/eta-train/checkpoints/",
                                      trainset_id, "-", code_version, "/"])
    trainer = _trainer(config, session, p, checkpoints)
    train = _TaggedTrainingStep(
        "Train",
        step_args=trainer.train(input_data_config=[
            InputData(channel_name="train", data_source=Join(on="/", values=[features_uri, "train"])),
            InputData(channel_name="valid", data_source=Join(on="/", values=[features_uri, "valid"])),
        ]),
        cache_config=CACHE,
        retry_policies=retry,
    )

    # 4. Evaluation of Topic 4: evaluation.json is read by the gate through a PropertyFile.
    evaluation_file = PropertyFile(name="Evaluation", output_name="evaluation", path="evaluation.json")
    evaluate = ProcessingStep(
        "Evaluate",
        step_args=processor(config, session, "evaluate", "eval").run(
            code=os.path.join(config["jobs_dir"], "evaluate.py"),
            inputs=[
                _input("model", train.properties.ModelArtifacts.S3ModelArtifacts, f"{IN}/model"),
                _input("test", Join(on="/", values=[features_uri, "test"]), f"{IN}/test"),
                _input("trainset", trainset_uri, f"{IN}/trainset"),
            ],
            outputs=[_output("evaluation", run_prefix, f"{OUT}/evaluation")],
            arguments=["--model", f"{IN}/model/model.tar.gz", "--test", f"{IN}/test", "--trainset",
                       trainset_path, "--billable-seconds", train.properties.BillableTimeInSeconds.to_string(),
                       "--out", f"{OUT}/evaluation"],
        ),
        property_files=[evaluation_file],
        cache_config=CACHE,
        retry_policies=retry,
    )
    evaluation_uri = Join(on="/", values=[evaluate.properties.ProcessingOutputConfig.Outputs["evaluation"].S3Output.S3Uri,
                                          "evaluation.json"])

    # 5. Packaging: the training output is model.joblib, the serving image of Topic 5 refuses pickle,
    # so the passed candidate becomes model.skops + metadata.json (eta_package.py in that image).
    serving_image = config.get("inference_image_uri") or config["processing_image_uri"]
    package_file = PropertyFile(name="PackageInfo", output_name="package", path="package.json")
    package = ProcessingStep(
        "Package",
        step_args=processor(config, session, "package", "prep", image_uri=serving_image).run(
            code=os.path.join(STEPS, "package_entry.py"),
            inputs=[_input("model", train.properties.ModelArtifacts.S3ModelArtifacts, f"{IN}/model")],
            outputs=[_output("package", run_prefix, f"{OUT}/package")],
            arguments=["--model-tar", f"{IN}/model/model.tar.gz", "--out", f"{OUT}/package"],
        ),
        property_files=[package_file],
        retry_policies=retry,
    )
    package_uri = Join(on="/", values=[package.properties.ProcessingOutputConfig.Outputs["package"].S3Output.S3Uri, "model.tar.gz"])

    # 6. Registration: a new version of name("eta") waiting for a human. The hyperparameters go into the
    # metadata in the form Topic 5 writes, so make v1-config can read this version later.
    hyperparameters = " ".join(f"{k}={v}" for k, v in sorted((config.get("hyperparameters") or {}).items()))
    builder = ModelBuilder(
        image_uri=serving_image,
        s3_model_data_url=package_uri,
        role_arn=config["job_role_arn"],
        env_vars=config.get("inference_env") or {},
        sagemaker_session=session,
    )
    register = ModelStep("Register", step_args=builder.register(
        model_package_group_name=config["model_package_group"],
        content_types=["application/json"],
        response_types=["application/json"],
        inference_instances=["ml.t2.medium"],
        approval_status="PendingManualApproval",
        model_metrics=ModelMetrics(model_statistics=MetricsSource(content_type="application/json", s3_uri=evaluation_uri)),
        customer_metadata_properties={
            "trainset_manifest": trainset_uri,
            "trainset_id": trainset_id,
            "package_sha256": JsonGet(step_name=package.name, property_file=package_file, json_path="package_sha256"),
            "code_version": code_version,
            "pipeline_execution_arn": ExecutionVariables.PIPELINE_EXECUTION_ARN,
            **({"hyperparameters": hyperparameters} if hyperparameters else {}),
        },
        description=Join(on=" ", values=["eta-train, new month", p["new_month"]]),
    ))

    failed = FailStep("GateFailed", error_message=Join(on=" ", values=[
        "The candidate did not pass the gate: verdict",
        JsonGet(step_name=evaluate.name, property_file=evaluation_file, json_path="verdict"),
        "MAE", JsonGet(step_name=evaluate.name, property_file=evaluation_file, json_path="metrics.overall.mae_candidate"),
        "threshold", p["mae_threshold"], "evaluation:", evaluation_uri,
    ]))

    gate = ConditionStep(
        "Gate",
        conditions=[
            ConditionEquals(left=JsonGet(step_name=evaluate.name, property_file=evaluation_file, json_path="verdict"), right="pass"),
            ConditionLessThanOrEqualTo(
                left=JsonGet(step_name=evaluate.name, property_file=evaluation_file, json_path="metrics.overall.mae_candidate"),
                right=p["mae_threshold"]),
        ],
        if_steps=[package, register],
        else_steps=[failed],
    )

    is_new = ConditionStep(
        "IsNewTrainset",
        conditions=[ConditionEquals(left=JsonGet(step_name=build.name, property_file=trainset_file, json_path="is_new"), right=True)],
        if_steps=[features, train, evaluate, gate],
        else_steps=[],
    )

    return Pipeline(
        name=config["pipeline_name"],
        parameters=list(p.values()),
        steps=[build, is_new],
        sagemaker_session=session,
    )


class _TaggedTrainingStep(TrainingStep):
    """SDK 3.25.0 writes the tags of a training job into the definition as key/value;
    the CreateTrainingJob API names them Key/Value, so this step writes them that way."""

    @property
    def arguments(self):
        request = super().arguments
        if request.get("Tags"):
            request["Tags"] = [{"Key": t.get("Key", t.get("key")), "Value": t.get("Value", t.get("value"))}
                               for t in request["Tags"]]
        return request


def _trainer(config, session, p, checkpoints):
    from sagemaker.train import ModelTrainer

    # Spot by default; make upsert SPOT=0 builds on-demand training when Spot capacity is missing for long.
    spot = config.get("spot", True)
    return ModelTrainer(
        training_image=config["processing_image_uri"],
        role=config["job_role_arn"],
        sagemaker_session=session,
        base_job_name=f"{config['name_prefix']}-eta-train",
        source_code=SourceCode(source_dir=config["jobs_dir"], entry_script="train.py"),
        compute=Compute(instance_type=p["train_instance"], instance_count=1, enable_managed_spot_training=spot),
        # Spot: SageMaker waits for capacity up to MaxWaitTimeInSeconds, then the job is Stopped.
        # On-demand takes no MaxWait: the API accepts it only with Spot.
        stopping_condition=(StoppingCondition(max_runtime_in_seconds=1800, max_wait_time_in_seconds=3600) if spot
                            else StoppingCondition(max_runtime_in_seconds=1800)),
        checkpoint_config=CheckpointConfig(s3_uri=checkpoints, local_path="/opt/ml/checkpoints"),
        output_data_config=OutputDataConfig(s3_output_path=f"s3://{config['models_bucket']}/pipelines/eta-train/models"),
        hyperparameters=config.get("hyperparameters") or {},
        # ModelTrainer takes Tag objects, not the {"Key", "Value"} dicts of course_tags()
        tags=[Tag(key=t["Key"], value=t["Value"]) for t in tags(config, "train")],
    )


def _input(name, uri, local_path, data_type="S3Prefix"):
    return ProcessingInput(input_name=name, s3_input=ProcessingS3Input(
        s3_uri=uri, local_path=local_path, s3_data_type=data_type, s3_input_mode="File"))


def _output(name, run_prefix, local_path):
    return ProcessingOutput(output_name=name, s3_output=ProcessingS3Output(
        s3_uri=Join(on="/", values=[run_prefix, name]), local_path=local_path, s3_upload_mode="EndOfJob"))
