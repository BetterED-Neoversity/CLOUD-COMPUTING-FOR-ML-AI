"""Start a Spot training job (ModelTrainer, SDK v3) on the latest features.

    python -m launch.train --run run1                 hyperparameters of runs.run1 in config/course.yaml
    python -m launch.train --run run2 --input-mode FastFile

Output: s3://<models>/<run>/<job>/output/model.tar.gz; checkpoints: s3://<models>/<run>/checkpoints/.
"""
import argparse

from launch.common import (CONFIG, TOPIC, boto_session, image_uri, latest, name, record, run_id, sdk_session,
                           terraform_outputs, training_tags)

METRIC_REGEX = r"valid_mae=([0-9.]+);"


def channel(channel_name, uri, input_mode):
    """A Channel, not InputData: SDK 3.25.0 turns InputData with an S3 URI into a channel with
    InputMode File, which overrides the mode of the job, so FastFile would be silently ignored."""
    from sagemaker.core.training.configs import Channel, DataSource, S3DataSource
    return Channel(channel_name=channel_name, input_mode=input_mode, data_source=DataSource(
        s3_data_source=S3DataSource(s3_data_type="S3Prefix", s3_uri=uri, s3_data_distribution_type="FullyReplicated")))


def locations(models_bucket, run):
    return {"output": f"s3://{models_bucket}/{run}/", "checkpoints": f"s3://{models_bucket}/{run}/checkpoints/"}


def build_trainer(role, image, session, hyperparameters, where):
    """ModelTrainer for one Spot run of jobs/train.py."""
    from sagemaker.core.training.configs import (CheckpointConfig, Compute, MetricDefinition, OutputDataConfig,
                                                 SourceCode, StoppingCondition)
    from sagemaker.train import ModelTrainer
    job = CONFIG["jobs"]["training"]
    # TODO(A): ModelTrainer on Spot ml.m5.large: enable_managed_spot_training, MaxWait > MaxRuntime (config jobs.training), output to where["output"], checkpoints to where["checkpoints"] with local path /opt/ml/checkpoints, metric valid_mae with METRIC_REGEX, environment {"TLC_IMAGE_URI": image} (metadata.json records the digest), tags=training_tags("train")
    raise NotImplementedError("TODO(A): build the ModelTrainer")
    return trainer


def describe(boto, job_name):
    d = boto.client("sagemaker").describe_training_job(TrainingJobName=job_name)
    return {"job_name": job_name, "status": d["TrainingJobStatus"], "secondary_status": d.get("SecondaryStatus"),
            "model_uri": d.get("ModelArtifacts", {}).get("S3ModelArtifacts"),
            "training_seconds": d.get("TrainingTimeInSeconds"), "billable_seconds": d.get("BillableTimeInSeconds"),
            "instance_type": d["ResourceConfig"]["InstanceType"], "instance_count": d["ResourceConfig"]["InstanceCount"],
            "arn": d["TrainingJobArn"]}


def start(run, hyperparameters, input_mode, where=None, wait=True, features=None):
    out = terraform_outputs()
    boto = boto_session()
    features = features or latest("features")
    image = image_uri(boto, out["ecr_repository_url"])
    where = where or locations(out["models_bucket"], run)
    trainer = build_trainer(out["job_role_arn"], image, sdk_session(out["models_bucket"], boto), hyperparameters, where)
    channels = [channel("train", features["features_uri"] + "train/", input_mode),
                channel("valid", features["features_uri"] + "valid/", input_mode)]
    trainer.train(input_data_config=channels, wait=wait, logs=wait)
    job_name = trainer._latest_training_job.training_job_name
    item = {"run": run, "hyperparameters": hyperparameters, "input_mode": input_mode, "image": image,
            "features_version": features["features_version"], "checkpoints": where["checkpoints"], "output": where["output"],
            **describe(boto, job_name)}
    if wait:
        record("training", item)
    return item


def main():
    p = argparse.ArgumentParser(prog="python -m launch.train")
    p.add_argument("--run", default="run1", help="a key of runs: in config/course.yaml")
    p.add_argument("--input-mode", default="File", choices=["File", "FastFile"])
    p.add_argument("--name", default=None, help="folder of the run in the models bucket (default <run>-<time>)")
    a = p.parse_args()
    item = start(a.name or run_id(a.run), CONFIG["runs"][a.run], a.input_mode)
    print(f"{item['job_name']}: {item['status']}, billable {item['billable_seconds']} s of {item['training_seconds']} s")
    print(f"model: {item['model_uri']}")


if __name__ == "__main__":
    main()
