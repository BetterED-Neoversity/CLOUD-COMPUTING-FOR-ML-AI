"""jobs/train_tracked.py: Topic 4's training unchanged, then one MLflow child run (local file store)."""
import json
import sys

import numpy as np

from conftest import TOPIC, features_frame

sys.path.insert(0, str(TOPIC / "jobs"))


def make_data(root):
    rng = np.random.default_rng(3)
    for split, rows in (("train", 1500), ("valid", 400)):
        (root / split).mkdir()
        features_frame(rng, rows).to_parquet(root / split / "part-0.parquet", index=False)


def run(tmp_path, monkeypatch, env, extra=()):
    import train_tracked
    make_data(tmp_path)
    model_dir = tmp_path / "model"
    monkeypatch.setattr(train_tracked, "MODEL_DIR", str(model_dir))
    for k in ("MLFLOW_TRACKING_URI", "MLFLOW_PARENT_RUN_ID", "MLFLOW_EXPERIMENT_NAME"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    argv = ["--train-dir", str(tmp_path / "train"), "--valid-dir", str(tmp_path / "valid"), "--model-dir", str(model_dir),
            "--checkpoint-dir", str(tmp_path / "ck"), "--max-iter", "20", "--step-iterations", "10", "--learning-rate", "0.07",
            *extra]
    assert train_tracked.main(argv) == 0
    return json.loads((model_dir / "metadata.json").read_text())


def test_without_mlflow_nothing_is_logged(tmp_path, monkeypatch, capsys):
    meta = run(tmp_path, monkeypatch, {})
    assert "mlflow_run_id" not in meta
    assert "nothing logged" in capsys.readouterr().out


def test_arguments_of_the_tuner_are_dropped(tmp_path, monkeypatch):
    """Automatic Model Tuning passes three arguments of its own; train.py stops on unknown ones."""
    import train_tracked
    extra = ["--_tuning_objective_metric", "valid_mae", "--sagemaker_program", "train_tracked.py",
             "--sagemaker_submit_directory", "s3://b/code/sourcedir.tar.gz"]
    assert train_tracked.without_tuner_args(["--learning-rate", "0.07", *extra]) == ["--learning-rate", "0.07"]
    assert run(tmp_path, monkeypatch, {}, extra)["valid_mae"] > 0


def test_child_run_with_history(tmp_path, monkeypatch):
    import mlflow
    store = f"sqlite:///{tmp_path / 'mlflow.db'}"
    mlflow.set_tracking_uri(store)
    mlflow.set_experiment("tlc-student-eta")
    with mlflow.start_run(run_name="tuning") as parent:
        pass
    meta = run(tmp_path, monkeypatch, {"MLFLOW_TRACKING_URI": store, "MLFLOW_EXPERIMENT_NAME": "tlc-student-eta", "MLFLOW_PARENT_RUN_ID": parent.info.run_id,
                                       "TRAINING_JOB_NAME": "tlc-trial-001", "TLC_DATASET_MANIFEST": "curated/manifests/green/v1.json"})
    child = mlflow.MlflowClient(store).get_run(meta["mlflow_run_id"])
    assert child.data.tags["mlflow.parentRunId"] == parent.info.run_id
    assert child.info.experiment_id == parent.info.experiment_id, "the trial logs into the student's own experiment"
    assert child.data.params["learning-rate"] == "0.07"
    assert child.data.tags["dataset_manifest"] == "curated/manifests/green/v1.json"
    history = mlflow.MlflowClient(store).get_metric_history(child.info.run_id, "valid_mae")
    assert [m.step for m in history] == [10, 20]


def test_metric_regex_matches_the_log_line_of_train_py(capsys, tmp_path, monkeypatch):
    """The tuner reads valid_mae from the log with this regex: a changed print makes tuning blind."""
    import re
    from steps.common import CONFIG
    run(tmp_path, monkeypatch, {})
    lines = [l for l in capsys.readouterr().out.splitlines() if l.startswith("iteration=")]
    found = [re.search(CONFIG["tuning"]["metric_regex"], l) for l in lines]
    assert lines and all(found), "every step line carries the metric"
    assert float(found[-1].group(1)) > 0



class FakeMlflow:
    """The calls of steps.common.mlflow_experiment; a local store has no real workspaces."""
    def __init__(self, workspaces):
        self.workspaces, self.calls = workspaces, []

    def list_workspaces(self):
        if self.workspaces is None:
            from mlflow.exceptions import MlflowException
            raise MlflowException("workspaces are not enabled")
        return [type("W", (), {"name": n, "default_artifact_root": r}) for n, r in self.workspaces.items()]

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))
        return call


def fake(monkeypatch, workspaces):
    import mlflow
    f = FakeMlflow(workspaces)
    for name in ("list_workspaces", "create_workspace", "update_workspace", "set_workspace", "set_tracking_uri",
                 "create_experiment", "set_experiment"):
        monkeypatch.setattr(mlflow, name, getattr(f, name))
    monkeypatch.setattr(mlflow, "get_experiment_by_name", lambda name: None)
    return f


OUT = {"mlflow_app_arn": "arn:aws:sagemaker:us-east-1:111122223333:mlflow-app/app-x", "mlflow_experiment": "tlc-student-eta",
       "models_bucket": "tlc-models-student-1", "name_prefix": "tlc-student"}


def test_experiment_in_the_workspace_of_the_student(monkeypatch):
    """The course App has workspaces: the workspace <prefix> gets mlflow/ of the student's own bucket as
    its artifact root, and the experiment no location of its own (such an App refuses one)."""
    from steps.common import mlflow_experiment
    f = fake(monkeypatch, {"default": None})
    assert mlflow_experiment(OUT) == "tlc-student-eta"
    assert ("create_workspace", ("tlc-student",), {"description": "experiments of tlc-student",
            "default_artifact_root": "s3://tlc-models-student-1/mlflow"}) in f.calls
    assert ("set_workspace", ("tlc-student",), {}) in f.calls
    assert ("create_experiment", ("tlc-student-eta",), {"artifact_location": None}) in f.calls


def test_experiment_in_an_app_without_workspaces(monkeypatch):
    from steps.common import mlflow_experiment
    f = fake(monkeypatch, None)
    mlflow_experiment(OUT)
    assert not [c for c in f.calls if c[0].endswith("_workspace")]
    assert ("create_experiment", ("tlc-student-eta",),
            {"artifact_location": "s3://tlc-models-student-1/mlflow/tlc-student-eta"}) in f.calls
