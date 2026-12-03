"""Automatic Model Tuning of homework 2's model: 4 Spot trials one after another, each an MLflow child run.

    python -m steps.tune              start, wait (≈10 min), record the trials
    python -m steps.tune --no-wait    start and return; `python -m steps.tune --collect <name>` later

Each trial is a training job of Topic 4's train.py wrapped by jobs/train_tracked.py, on the same
features as homework 2. The parent MLflow run is opened here, on your machine, and its id goes to
every trial through the environment.

The Spot quota of the course account is shared by the whole group. If the start is refused with
ResourceLimitExceeded, the step waits and tries again; --on-demand runs the trials without Spot.
"""
import argparse
import os
import shutil
import time

from steps.common import (CONFIG, T04, TOPIC, boto_session, course_tags, dataset_manifest_value, git_commit,
                          homework2, image_by_digest, mlflow_experiment, name, name_prefix, record, sdk_session,
                          terraform_outputs)

SOURCE = TOPIC / "build" / "source"


def build_source():
    """jobs/train_tracked.py of this topic and Topic 4's train.py, unchanged."""
    if SOURCE.exists():
        shutil.rmtree(SOURCE)
    SOURCE.mkdir(parents=True)
    shutil.copy2(T04 / "jobs" / "train.py", SOURCE / "train.py")
    shutil.copy2(TOPIC / "jobs" / "train_tracked.py", SOURCE / "train_tracked.py")
    return SOURCE


def channel(channel_name, uri):
    from sagemaker.core.training.configs import Channel, DataSource, S3DataSource
    return Channel(channel_name=channel_name, input_mode="File", data_source=DataSource(
        s3_data_source=S3DataSource(s3_data_type="S3Prefix", s3_uri=uri, s3_data_distribution_type="FullyReplicated")))


def trial_inputs(trainer, features_uri, source_dir):
    """train, valid and the code of the trials. SDK 3.25.0 gives the trials of a tuner no «code»
    channel, and the container starts the entry script from it."""
    code = trainer.create_input_data_channel(channel_name="code", data_source=str(source_dir),
                                             key_prefix=f"{trainer.base_job_name}/tuning-code",
                                             ignore_patterns=["__pycache__"])
    return [channel("train", features_uri + "train/"), channel("valid", features_uri + "valid/"), code]


def build_trainer(role, image, session, models_bucket, environment, source_dir, spot=True):
    """ModelTrainer of one trial. No tags here: SDK 3.25.0 copies the trainer's Tag objects into the
    tuner's list of dicts and then fails on tag["Key"]; the tuner gets the tags instead.
    spot=False (make tune ON_DEMAND=1) drops Spot and its wait time: the same trial at the on-demand price."""
    from sagemaker.core.training.configs import Compute, OutputDataConfig, SourceCode, StoppingCondition
    from sagemaker.train import ModelTrainer
    t = CONFIG["trial"]
    return ModelTrainer(
        sagemaker_session=session, role=role, training_image=image, base_job_name=name("trial"),
        source_code=SourceCode(source_dir=str(source_dir), entry_script="train_tracked.py", ignore_patterns=["__pycache__"]),
        compute=Compute(instance_type=t["instance_type"], instance_count=t["instance_count"],
                        volume_size_in_gb=t["volume_gb"], enable_managed_spot_training=spot),
        stopping_condition=StoppingCondition(max_runtime_in_seconds=t["max_runtime_s"],
                                             max_wait_time_in_seconds=t["max_wait_s"] if spot else None),
        output_data_config=OutputDataConfig(s3_output_path=f"s3://{models_bucket}/tuning/"),
        hyperparameters={k: str(v) for k, v in CONFIG["tuning"]["static"].items()},
        environment=environment,
    )


def parameter_ranges():
    from sagemaker.core.parameter import ContinuousParameter, IntegerParameter
    out = {}
    for key, r in CONFIG["tuning"]["ranges"].items():
        cls = ContinuousParameter if r["type"] == "continuous" else IntegerParameter
        out[key] = cls(r["min"], r["max"], scaling_type=r.get("scaling", "Auto"))
    return out


def tune_base_name():
    """At most 20 characters: the service adds a time stamp and allows 32. The start of the prefix
    and «-tune» always stay, so make leftovers and the saved query find the job."""
    return f"{name_prefix()[:15]}-tune"


def build_tuner(trainer, max_jobs=None, max_parallel_jobs=None):
    """max_jobs / max_parallel_jobs override the config: make tune TRIALS=2 is the short run."""
    from sagemaker.train.tuner import HyperparameterTuner
    c = {**CONFIG["tuning"], **{k: v for k, v in (("max_jobs", max_jobs), ("max_parallel_jobs", max_parallel_jobs)) if v}}
    # TODO: HyperparameterTuner: Bayesian, valid_mae Minimize with the regex of train.py, 4 jobs, 1 at a time, tags course_tags("tune") (lesson: «HyperparameterTuner у SDK v3»)
    raise NotImplementedError("TODO: build the HyperparameterTuner")


def start_with_retry(start, attempts=None, pause_s=None, sleep=time.sleep):
    """start() again while the account refuses it with ResourceLimitExceeded (the quota is shared)."""
    from botocore.exceptions import ClientError
    attempts = attempts or CONFIG["tuning"]["start_attempts"]
    pause_s = pause_s or CONFIG["tuning"]["start_pause_s"]
    for attempt in range(1, attempts + 1):
        try:
            return start()
        except ClientError as e:
            if e.response["Error"]["Code"] != "ResourceLimitExceeded" or attempt == attempts:
                raise
            print(f"ResourceLimitExceeded (the quota is busy): attempt {attempt} of {attempts}, next in {pause_s} s",
                  flush=True)
            sleep(pause_s)


def trials(boto, tuning_job):
    """Every training job of the tuning job with its hyperparameters, metric and billable time."""
    sm = boto.client("sagemaker")
    pages = sm.get_paginator("list_training_jobs_for_hyper_parameter_tuning_job").paginate(
        HyperParameterTuningJobName=tuning_job)
    out = []
    for summary in (s for page in pages for s in page["TrainingJobSummaries"]):
        d = sm.describe_training_job(TrainingJobName=summary["TrainingJobName"])
        metric = summary.get("FinalHyperParameterTuningJobObjectiveMetric", {}).get("Value")
        out.append({"job_name": d["TrainingJobName"], "status": d["TrainingJobStatus"],
                    "failure_reason": d.get("FailureReason"), "valid_mae": metric,
                    "hyperparameters": {k: v for k, v in summary["TunedHyperParameters"].items()},
                    "billable_seconds": d.get("BillableTimeInSeconds"), "training_seconds": d.get("TrainingTimeInSeconds"),
                    "model_uri": d.get("ModelArtifacts", {}).get("S3ModelArtifacts"), "arn": d["TrainingJobArn"]})
    return sorted(out, key=lambda t: (t["valid_mae"] is None, t["valid_mae"] or 0))


def collect(boto, tuning_job, parent_run_id, hw, image):
    d = boto.client("sagemaker").describe_hyper_parameter_tuning_job(HyperParameterTuningJobName=tuning_job)
    found = trials(boto, tuning_job)
    best = d.get("BestTrainingJob", {}).get("TrainingJobName")
    item = record("tuning", {"tuning_job": tuning_job, "status": d["HyperParameterTuningJobStatus"],
                             "parent_run_id": parent_run_id, "best": best, "trials": found,
                             "features_version": hw["features"]["features_version"],
                             "static": CONFIG["tuning"]["static"], "image": image})
    for t in found:
        print(f"{t['job_name']}: {t['status']}, valid_mae {t['valid_mae']}, billable {t['billable_seconds']} s, {t['hyperparameters']}")
    print(f"best: {best}")
    winner = next((t for t in found if t["job_name"] == best), None)
    if parent_run_id and winner and winner["valid_mae"] is not None:
        from mlflow import MlflowClient
        mlflow_experiment(terraform_outputs())  # the workspace of the parent run
        client = MlflowClient()
        client.log_metric(parent_run_id, "best_valid_mae", winner["valid_mae"])
        client.set_tag(parent_run_id, "best_training_job", best)
    return item


def main():
    p = argparse.ArgumentParser(prog="python -m steps.tune")
    p.add_argument("--no-wait", action="store_true")
    p.add_argument("--collect", metavar="TUNING_JOB", help="record the trials of a finished tuning job")
    p.add_argument("--parent-run-id", default=None)
    p.add_argument("--trials", type=int, default=None, help="number of trials (default 4 from the config)")
    p.add_argument("--parallel", type=int, default=None, help="trials at once (default 1; never above the free Spot quota)")
    p.add_argument("--on-demand", action="store_true", help="trials without Spot, if the Spot quota stays busy")
    a = p.parse_args()
    out, boto, hw = terraform_outputs(), boto_session(), homework2()
    image = image_by_digest(boto, out["ecr_repository_url"], CONFIG["image_tag"])
    if a.collect:
        collect(boto, a.collect, a.parent_run_id, hw, image)
        return

    import mlflow
    experiment = mlflow_experiment(out)
    parent = mlflow.start_run(run_name=f"tuning {name('tune')}", tags={"stage": "tuning",
                              "features_version": hw["features"]["features_version"]})
    env = {"MLFLOW_TRACKING_URI": out["mlflow_app_arn"], "MLFLOW_EXPERIMENT_NAME": experiment,
           "MLFLOW_WORKSPACE": os.environ.get("MLFLOW_WORKSPACE", ""), "MLFLOW_PARENT_RUN_ID": parent.info.run_id, "TLC_DATASET_MANIFEST": dataset_manifest_value(hw["features"]),
           "TLC_FEATURES_VERSION": hw["features"]["features_version"], "TLC_CODE_COMMIT": git_commit(),
           "TLC_IMAGE_URI": image}
    trainer = build_trainer(out["job_role_arn"], image, sdk_session(out["models_bucket"], boto),
                            out["models_bucket"], env, build_source(), spot=not a.on_demand)
    tuner = build_tuner(trainer, a.trials, a.parallel)
    inputs = trial_inputs(trainer, hw["features"]["features_uri"], SOURCE)
    start_with_retry(lambda: tuner.tune(inputs=inputs, wait=False))
    job = tuner.latest_tuning_job.hyper_parameter_tuning_job_name
    mlflow.end_run()
    record("tuning_started", {"tuning_job": job, "parent_run_id": parent.info.run_id})
    print(f"tuning job {job} started; parent MLflow run {parent.info.run_id}")
    print(f"if this terminal closes, the job goes on; later: make collect TUNING_JOB={job} PARENT={parent.info.run_id}")
    if a.no_wait:
        return
    tuner.wait()
    collect(boto, job, parent.info.run_id, hw, image)


if __name__ == "__main__":
    main()
