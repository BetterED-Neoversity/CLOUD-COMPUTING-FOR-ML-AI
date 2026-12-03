"""The pipeline name("eta-monitor"): one ProcessingStep that runs monitor/monitor.py once a day.

    python3 monitor/pipeline.py --definition > evidence/monitor-pipeline.json   # offline, no AWS call
    python3 monitor/pipeline.py --upsert                                       # create or update it

Settings come from monitor.env (`make env`): buckets, the job role of core (the pipeline runs
with it too), the image tlc-prep:processing by digest, train_stats.json of Topic 4, the
namespace of the monitoring metrics.
SageMaker Python SDK v3 (sagemaker-mlops): Pipeline, ProcessingStep, ScriptProcessor.
"""
import argparse
import json
import os
import sys
from pathlib import Path

import boto3
from sagemaker.core.processing import ScriptProcessor
from sagemaker.core.shapes import ProcessingInput, ProcessingOutput, ProcessingS3Input, ProcessingS3Output
from sagemaker.core.workflow.parameters import ParameterString
from sagemaker.core.workflow.pipeline_context import PipelineSession
from sagemaker.mlops.workflow.pipeline import Pipeline
from sagemaker.mlops.workflow.steps import ProcessingStep

# tlc_prep.naming: the library of Topic 2 in the folder next to this topic; homework 4 keeps
# its own copy in tlc_prep/, and its Makefile puts that folder on PYTHONPATH
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "t02-iac-containers" / "tlc-prep" / "src"))
from tlc_prep.naming import course_tags, name  # noqa: E402

INPUT = "/opt/ml/processing/input"
OUTPUT = "/opt/ml/processing/output"


def env(key):
    value = os.environ.get(key)
    if not value:
        sys.exit(f"{key} is not set: run `make env` and `source monitor.env`")
    return value


def s3_input(name, uri):
    return ProcessingInput(input_name=name, s3_input=ProcessingS3Input(
        s3_uri=uri, local_path=f"{INPUT}/{name}", s3_data_type="S3Prefix", s3_input_mode="File"))


def build(session):
    data, models = env("DATA_BUCKET"), env("MODELS_BUCKET")
    day = ParameterString(name="Day", default_value="")
    processor = ScriptProcessor(
        role=env("JOB_ROLE_ARN"),
        image_uri=env("PROCESSING_IMAGE_URI"),
        command=["python3"],
        instance_count=1,
        instance_type="ml.t3.medium",
        volume_size_in_gb=5,
        max_runtime_in_seconds=1800,
        base_job_name=name("eta-monitor"),
        sagemaker_session=session,
        env={"MONITOR_NAMESPACE": env("MONITOR_NAMESPACE"), "AWS_DEFAULT_REGION": session.boto_region_name},
        tags=course_tags("monitor"),
    )
    args = processor.run(
        code=f"s3://{models}/code/monitor/monitor.py",
        inputs=[
            s3_input("log", f"s3://{data}/{env('PREDICTION_LOG_PREFIX').strip('/')}/"),
            s3_input("trips", f"s3://{data}/validated/green/"),
            s3_input("stats", env("TRAIN_STATS_URI")),
            s3_input("config", f"s3://{data}/reports/monitoring/config/"),
        ],
        outputs=[ProcessingOutput(output_name="report", s3_output=ProcessingS3Output(
            s3_uri=f"s3://{data}/reports/monitoring/", local_path=OUTPUT, s3_upload_mode="EndOfJob"))],
        arguments=[
            "--log", f"{INPUT}/log", "--trips", f"{INPUT}/trips", "--train-stats", f"{INPUT}/stats",
            "--calibration", f"{INPUT}/config/calibration.csv", "--reference", f"{INPUT}/config/prediction_reference.json",
            "--zones", f"{INPUT}/config/taxi_zone_lookup.csv", "--cbd-zones", f"{INPUT}/config/cbd_zones.json",
            "--day", day, "--out", OUTPUT, "--publish",
        ],
    )
    step = ProcessingStep(name="monitor", step_args=args)
    return Pipeline(name=name("eta-monitor"), parameters=[day], steps=[step], sagemaker_session=session,
                    pipeline_experiment_config=None)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--definition", action="store_true", help="print the pipeline definition JSON")
    g.add_argument("--upsert", action="store_true", help="create or update the pipeline")
    a = p.parse_args(argv)
    region = os.environ.get("AWS_REGION", "us-east-1")
    session = PipelineSession(boto_session=boto3.Session(region_name=region),
                              default_bucket=env("MODELS_BUCKET"), default_bucket_prefix="code")
    pipeline = build(session)
    if a.definition:
        print(json.dumps(json.loads(pipeline.definition()), indent=1))
    else:
        response = pipeline.upsert(role_arn=env("PIPELINE_ROLE_ARN"), description="Daily drift and quality of ETA (homework 4)",
                                   tags=course_tags("monitor"))
        print(response["PipelineArn"])


if __name__ == "__main__":
    main()
