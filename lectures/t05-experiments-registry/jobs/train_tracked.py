"""Topic 4's train.py with an MLflow run around it: the entry script of the Topic 5 trials.

The tuning step puts this file next to an unchanged copy of homework/dz2-sagemaker-training/jobs/train.py
in one source folder, so the model, the metric line «valid_mae=<x>;» and model.tar.gz stay
exactly those of homework 2. After training it logs to the MLflow App:
    parameters    the hyperparameters of the run (AMT passes them as --<name> <value>)
    metrics       valid_mae after every step (step = iteration), the final valid_mae
    tags          training job, image, dataset manifest, features version, commit
    artifact      metadata.json of the model
and links the run to the parent run of the launcher (tag mlflow.parentRunId).

Environment, set by the launcher (steps/tune.py, steps/track.py):
    MLFLOW_TRACKING_URI      ARN of the MLflow App (the sagemaker-mlflow plugin signs the calls)
    MLFLOW_EXPERIMENT_NAME   your experiment <prefix>-eta, created by the launcher
    MLFLOW_WORKSPACE         your workspace <prefix> in the course App (empty in your own App)
    MLFLOW_PARENT_RUN_ID     the parent run; empty for a single run
    TLC_DATASET_MANIFEST, TLC_FEATURES_VERSION, TLC_CODE_COMMIT, TLC_IMAGE_URI
Without MLFLOW_TRACKING_URI, or without the mlflow package, it trains and says that nothing
was logged: the jobs of Topics 4 and 7 never depend on it.
"""
import json
import os
import sys

import train

MODEL_DIR = os.environ.get("SM_MODEL_DIR", "/opt/ml/model")
# Automatic Model Tuning adds hyperparameters of its own that train.py does not know
TUNER_ARGS = ("--_tuning_objective_metric", "--sagemaker_program", "--sagemaker_submit_directory")
TAG_ENV = {"dataset_manifest": "TLC_DATASET_MANIFEST", "features_version": "TLC_FEATURES_VERSION",
           "code_commit": "TLC_CODE_COMMIT", "image_uri": "TLC_IMAGE_URI", "training_job_name": "TRAINING_JOB_NAME"}


def without_tuner_args(argv):
    """Drops each of TUNER_ARGS with its value."""
    out, i = [], 0
    while i < len(argv):
        if argv[i] in TUNER_ARGS:
            i += 2
        else:
            out.append(argv[i])
            i += 1
    return out


def hyperparameters(argv):
    """--learning-rate 0.07 --max-leaf-nodes 63 → {"learning-rate": "0.07", "max-leaf-nodes": "63"}."""
    out, i = {}, 0
    while i < len(argv):
        if argv[i].startswith("--") and i + 1 < len(argv) and not argv[i + 1].startswith("--"):
            out[argv[i][2:]] = argv[i + 1]
            i += 2
        else:
            i += 1
    return out


def log_run(meta, params, env=os.environ):
    import mlflow
    mlflow.set_experiment(env.get("MLFLOW_EXPERIMENT_NAME", "tlc-eta"))
    parent = env.get("MLFLOW_PARENT_RUN_ID") or None
    tags = {k: env[v] for k, v in TAG_ENV.items() if env.get(v)}
    if parent:
        tags["mlflow.parentRunId"] = parent
    with mlflow.start_run(run_name=env.get("TRAINING_JOB_NAME"), tags=tags) as run:
        mlflow.log_params(params)
        for point in meta["history"]:
            mlflow.log_metric("valid_mae", point["valid_mae"], step=point["iteration"])
        mlflow.log_metric("final_valid_mae", meta["valid_mae"])
        mlflow.log_metric("train_rows", meta["train_rows"])
        mlflow.log_dict(meta, "metadata.json")
        return run.info.run_id


def main(argv=None):
    argv = without_tuner_args(sys.argv[1:] if argv is None else argv)
    code = train.main(argv)
    meta_path = os.path.join(MODEL_DIR, "metadata.json")
    if code or not os.path.exists(meta_path):
        return code  # stopped before the end (Spot interruption): the next job logs the run
    if not os.environ.get("MLFLOW_TRACKING_URI"):
        print("mlflow: MLFLOW_TRACKING_URI is not set, nothing logged", flush=True)
        return 0
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    try:
        run_id = log_run(meta, hyperparameters(argv))
    except ImportError as e:
        print(f"mlflow: the package is missing ({e}), nothing logged", flush=True)
        return 0
    # The run id goes into metadata.json of the model, so packaging and the registry find it.
    meta["mlflow_run_id"] = run_id
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    print(f"mlflow: run {run_id} logged", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
