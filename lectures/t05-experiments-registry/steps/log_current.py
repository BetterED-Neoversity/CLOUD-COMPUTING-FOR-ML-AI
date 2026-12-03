"""Lab step 1: the homework 2 model as an MLflow run «current», logged from your machine.

    python -m steps.log_current

Homework 2 trained without MLflow. This step reads what Topic 4 recorded (hyperparameters, job,
image, features, evaluation.json) and metadata.json inside its model.tar.gz, and logs them as one
run of your experiment <prefix>-eta with the tag stage=current. The trials of step 2 log
themselves from inside their jobs (jobs/train_tracked.py).
"""
import io
import json
import tarfile

from steps.common import (boto_session, dataset_manifest_value, git_commit, homework2, mlflow_experiment, record,
                          split_s3, terraform_outputs)


def read_model_metadata(s3, model_uri):
    bucket, key = split_s3(model_uri)
    body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    with tarfile.open(fileobj=io.BytesIO(body), mode="r:gz") as tar:
        return json.load(tar.extractfile("metadata.json"))


def read_json(s3, uri):
    bucket, key = split_s3(uri)
    return json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())


def main():
    import mlflow
    out, boto, hw = terraform_outputs(), boto_session(), homework2()
    s3 = boto.client("s3")
    current, features = hw["current"], hw["features"]
    meta = read_model_metadata(s3, current["model_uri"])
    evaluation = read_json(s3, hw["evaluation"]["evaluation_uri"])
    mlflow_experiment(out)
    tags = {"stage": "current", "source": "homework-2", "training_job_name": current["job_name"],
            "image_uri": current["image"], "features_version": features["features_version"],
            "dataset_manifest": dataset_manifest_value(features), "code_commit": git_commit(),
            "verdict": evaluation["verdict"]}
    with mlflow.start_run(run_name=f"current {current['run']}", tags=tags) as run:
        mlflow.log_params({k: str(v) for k, v in current["hyperparameters"].items()})
        for point in meta["history"]:
            mlflow.log_metric("valid_mae", point["valid_mae"], step=point["iteration"])
        mlflow.log_metric("final_valid_mae", meta["valid_mae"])
        mlflow.log_metric("test_mae", evaluation["metrics"]["overall"]["mae_candidate"])
        mlflow.log_dict(meta, "metadata.json")
        mlflow.log_dict(evaluation, "evaluation.json")
    record("mlflow", {"stage": "current", "run": current["run"], "mlflow_run_id": run.info.run_id,
                      "training_job_name": current["job_name"]})
    print(f"MLflow run {run.info.run_id}: current = {current['job_name']}, test MAE "
          f"{evaluation['metrics']['overall']['mae_candidate']}")


if __name__ == "__main__":
    main()
