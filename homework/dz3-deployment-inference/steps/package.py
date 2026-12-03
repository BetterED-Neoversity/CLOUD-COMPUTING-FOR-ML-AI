"""A serving package without pickle: model.skops + metadata.json with SHA256 (make start runs it).

    python -m steps.package --which current      the homework 2 model
    python -m steps.package --which candidate    the best trial (or --trial <job name>)

The training output (model.tar.gz with model.joblib) is downloaded from the address that
DescribeTrainingJob reports for that job. The conversion is image/eta_package.py: joblib is loaded once,
there, where we know the file comes from our own job; from now on only model.skops travels. The package is
checked by loading it with image/eta_inference.py, the code of the endpoint, before it is uploaded to
s3://<models>/registry/<training job>/model.tar.gz.

The reference run and the reference candidate of the course (their `checkpoint` flag in evidence/hw2_jobs.json
and evidence/jobs.json) were trained in another account: their model.tar.gz is read from your models bucket,
where scripts/restore_reference.sh copied it, and checked against the sha256 of the reference set.
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

from steps.common import TOPIC, boto_session, homework2, latest, load_jobs, record, split_s3, terraform_outputs

sys.path.insert(0, str(TOPIC / "image"))
from eta_package import build_package, sha256_bytes  # noqa: E402


def source(which, trial=None):
    """Training job, model URI and hyperparameters of «current» or «candidate»."""
    if which == "current":
        c = homework2()["current"]
        return {"training_job_name": c["job_name"], "model_uri": c["model_uri"], "hyperparameters": c["hyperparameters"],
                "training_image": c["image"], "checkpoint_sha256": c.get("model_tar_sha256") if c.get("checkpoint") else None}
    tuning = latest("tuning")
    t = next(x for x in tuning["trials"] if x["job_name"] == (trial or tuning["best"]))
    return {"training_job_name": t["job_name"], "model_uri": t["model_uri"],
            "hyperparameters": {**tuning["static"], **t["hyperparameters"]}, "training_image": tuning["image"],
            "checkpoint_sha256": t.get("model_tar_sha256") if tuning.get("checkpoint") else None}


def mlflow_run_id(meta, training_job_name):
    """A trial writes its run id into metadata.json; a model without one has no MLflow run here."""
    if meta.get("mlflow_run_id"):
        return meta["mlflow_run_id"]
    logged = [m for m in load_jobs().get("mlflow", []) if m.get("training_job_name") == training_job_name]
    return logged[-1]["mlflow_run_id"] if logged else ""


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m steps.package")
    p.add_argument("--which", choices=["current", "candidate"], required=True)
    p.add_argument("--trial", default=None)
    a = p.parse_args(argv)
    out, boto = terraform_outputs(), boto_session()
    s3, sm = boto.client("s3"), boto.client("sagemaker")
    src = source(a.which, a.trial)
    if src["checkpoint_sha256"]:
        reported = src["model_uri"]  # the reference run of the course: its job lives in another account
    else:
        reported = sm.describe_training_job(TrainingJobName=src["training_job_name"])["ModelArtifacts"]["S3ModelArtifacts"]
        if reported != src["model_uri"]:
            sys.exit(f"{src['model_uri']} is not the artifact of {src['training_job_name']} ({reported})")
    with tempfile.TemporaryDirectory() as tmp:
        training_tar = Path(tmp) / "training.tar.gz"
        bucket, key = split_s3(reported)
        s3.download_file(bucket, key, str(training_tar))
        if src["checkpoint_sha256"] and sha256_bytes(training_tar) != src["checkpoint_sha256"]:
            sys.exit("the checkpoint model.tar.gz does not match the sha256 of the course's reference set")
        meta = build_package(training_tar, Path(tmp) / "out", {"training_job_name": src["training_job_name"]})
        package_key = f"registry/{src['training_job_name']}/model.tar.gz"
        s3.upload_file(str(Path(tmp) / "out" / "model.tar.gz"), out["models_bucket"], package_key)
    item = record("package", {"which": a.which, "training_job_name": src["training_job_name"],
                              "hyperparameters": src["hyperparameters"], "training_model_uri": reported,
                              "training_image": src["training_image"],
                              "package_uri": f"s3://{out['models_bucket']}/{package_key}",
                              "model_sha256": meta["sha256"]["model.skops"], "package_sha256": meta["package_sha256"],
                              "mlflow_run_id": mlflow_run_id(meta, src["training_job_name"]), "versions": meta.get("versions")})
    print(json.dumps(item, indent=2))


if __name__ == "__main__":
    main()
