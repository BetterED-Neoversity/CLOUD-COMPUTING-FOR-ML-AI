"""Run quality/score.py as a Processing job: one version, one window (homework 4, step 6).

    python3 quality/launch.py --version v1 --model s3://<models>/<run>/output/model.tar.gz \
        --features s3://<data>/features/<features_version>/ --from 2025-02-01 --to 2025-03-01

Batch transform has a quota of 0 on a new account, so scoring is a Processing job on
ml.t3.large with the tags course / component = eval / owner. The outputs land in
s3://<data>/reports/quality/scores/; `make scores-down` copies them into evidence/scores/.
"""
import argparse
import os
import sys
from pathlib import Path

import boto3
from sagemaker.core.helper.session_helper import Session
from sagemaker.core.processing import ScriptProcessor
from sagemaker.core.shapes import ProcessingInput, ProcessingOutput, ProcessingS3Input, ProcessingS3Output

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "t02-iac-containers" / "tlc-prep" / "src"))
from tlc_prep.naming import course_tags, name  # noqa: E402

INPUT, OUTPUT = "/opt/ml/processing/input", "/opt/ml/processing/output"


def env(key):
    value = os.environ.get(key)
    if not value:
        sys.exit(f"{key} is not set: run `make env` and `source monitor.env`")
    return value


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--version", required=True)
    p.add_argument("--model", required=True, help="S3 URI of model.tar.gz")
    p.add_argument("--features", required=True, help="S3 prefix of the feature files")
    p.add_argument("--from", dest="start", required=True)
    p.add_argument("--to", dest="end", required=True)
    p.add_argument("--wait", action="store_true")
    a = p.parse_args(argv)
    data, models = env("DATA_BUCKET"), env("MODELS_BUCKET")
    session = Session(boto_session=boto3.Session(region_name=os.environ.get("AWS_REGION", "us-east-1")),
                      default_bucket=models, default_bucket_prefix="code")
    processor = ScriptProcessor(
        role=env("JOB_ROLE_ARN"), image_uri=env("PROCESSING_IMAGE_URI"), command=["python3"],
        instance_count=1, instance_type="ml.t3.large", volume_size_in_gb=10, max_runtime_in_seconds=3600,
        base_job_name=name(f"eta-score-{a.version}"), sagemaker_session=session, tags=course_tags("eval"),
    )

    def s3_input(input_name, uri):
        return ProcessingInput(input_name=input_name, s3_input=ProcessingS3Input(
            s3_uri=uri, local_path=f"{INPUT}/{input_name}", s3_data_type="S3Prefix", s3_input_mode="File"))

    processor.run(
        code=f"s3://{models}/code/quality/score.py",
        inputs=[s3_input("features", a.features), s3_input("model", a.model),
                s3_input("config", f"s3://{data}/reports/monitoring/config/")],
        outputs=[ProcessingOutput(output_name="scores", s3_output=ProcessingS3Output(
            s3_uri=f"s3://{data}/reports/quality/scores/", local_path=OUTPUT, s3_upload_mode="EndOfJob"))],
        arguments=["--features", f"{INPUT}/features", "--model", f"{INPUT}/model", "--version", a.version,
                   "--from", a.start, "--to", a.end, "--zones", f"{INPUT}/config/taxi_zone_lookup.csv",
                   "--cbd-zones", f"{INPUT}/config/cbd_zones.json", "--out", OUTPUT],
        wait=a.wait, logs=a.wait,
    )
    print(f"started {processor.latest_job.processing_job_name}")


if __name__ == "__main__":
    main()
