"""Lab step 6: the registered version answers locally — InferenceSpec in Mode.IN_PROCESS, no endpoint.

    python -m steps.inprocess --which candidate     download the package of that version and check it
    python -m steps.inprocess --model-dir <folder>  a package folder you already have

ModelBuilder of SDK v3 starts its local FastAPI server in this Python process, loads the model
through spec/eta_spec.py (the same eta_inference.py the ETA image runs: SHA256, trusted
types) and sends the sample of SchemaBuilder. Nothing is created in AWS by this step, but it
needs your AWS login: it reads the stack outputs, describes the version and downloads its package.
"""
import argparse
import json
import sys
import tarfile
from pathlib import Path

from steps.common import TOPIC, boto_session, latest, sdk_session, split_s3, terraform_outputs

sys.path.insert(0, str(TOPIC / "spec"))


def check(model_dir, role_arn, session):
    """role_arn and a session with our bucket: without them ModelBuilder asks IAM who you are and
    creates the bucket sagemaker-<region>-<account> (SDK 3.25.0, _get_serve_setting)."""
    import eta_spec
    from sagemaker.serve.mode.function_pointers import Mode
    from sagemaker.serve.model_builder import ModelBuilder
    builder = ModelBuilder(inference_spec=eta_spec.EtaSpec(str(model_dir)), schema_builder=eta_spec.schema_builder(),
                           mode=Mode.IN_PROCESS, model_path=str(model_dir), role_arn=role_arn,
                           sagemaker_session=session)
    builder.build()
    endpoint = builder.deploy_local()
    try:
        return endpoint.invoke(body=eta_spec.SAMPLE_INPUT).body  # InvokeEndpointOutput, as from a real endpoint
    finally:
        mode = builder.modes.get(str(Mode.IN_PROCESS))
        if mode is not None:
            mode.destroy_server()


def download(which):
    arn = latest("registry", which=which)["model_package_arn"]
    sm = boto_session().client("sagemaker")
    url = sm.describe_model_package(ModelPackageName=arn)["InferenceSpecification"]["Containers"][0]["ModelDataUrl"]
    folder = TOPIC / "data" / f"package-{which}"  # make serve-local runs the ETA image on this folder
    folder.mkdir(parents=True, exist_ok=True)
    bucket, key = split_s3(url)
    boto_session().client("s3").download_file(bucket, key, str(folder / "model.tar.gz"))
    with tarfile.open(folder / "model.tar.gz", "r:gz") as tar:
        tar.extractall(folder / "model", filter="data")
    return folder / "model"


def main():
    p = argparse.ArgumentParser(prog="python -m steps.inprocess")
    p.add_argument("--which", choices=["current", "candidate"])
    p.add_argument("--model-dir")
    a = p.parse_args()
    model_dir = Path(a.model_dir) if a.model_dir else download(a.which or "candidate")
    out = terraform_outputs()
    print(json.dumps(check(model_dir, out["job_role_arn"], sdk_session(out["models_bucket"])), indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
