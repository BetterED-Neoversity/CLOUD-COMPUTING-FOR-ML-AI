"""Sessions for the SDK: a real one for upsert and start, an offline one for tests and CI.

The offline session has dummy keys and refuses every network call, so building
pipeline.definition() proves that the definition needs no AWS account: code that
would be uploaded gets its S3 address without the upload.
"""
import os

# Telemetry of the SDK is off: tests and CI make no network calls, students' runs send nothing.
SDK_CONFIG = {"SchemaVersion": "1.0", "SageMaker": {"PythonSDK": {"Modules": {"TelemetryOptOut": True}}}}
CODE_PREFIX = "pipelines/eta-train/code"


class NetworkBlocked(RuntimeError):
    pass


def _block(request, **kwargs):
    raise NetworkBlocked(f"offline build tried to call {request.url}")


def make_session(config, offline=False):
    import boto3
    from sagemaker.core.workflow.pipeline_context import PipelineSession

    if offline:
        boto_session = boto3.Session(aws_access_key_id="offline", aws_secret_access_key="offline",
                                     region_name=config.get("region", "us-east-1"))
        boto_session.events.register("before-send", _block)
    else:
        boto_session = boto3.Session(region_name=config.get("region", "us-east-1"))

    session = PipelineSession(boto_session=boto_session, default_bucket=config["models_bucket"],
                              default_bucket_prefix=CODE_PREFIX, sagemaker_config=SDK_CONFIG)
    if offline:
        # default_bucket() checks the bucket with HeadBucket and creates it when missing
        session._default_bucket = config["models_bucket"]

        def upload_data(path, bucket=None, key_prefix="data", **kwargs):
            return f"s3://{bucket or config['models_bucket']}/{key_prefix}/{os.path.basename(path)}"

        session.upload_data = upload_data
    return session
