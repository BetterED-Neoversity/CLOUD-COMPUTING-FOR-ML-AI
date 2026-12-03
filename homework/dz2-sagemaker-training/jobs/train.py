"""Training script of homework 2: trip duration with HistGradientBoostingRegressor, resumable.

ModelTrainer (SDK v3) runs it as `python train.py --<hyperparameter> <value> ...` inside the
image tlc-prep:processing. Paths follow the SageMaker training contract:
    /opt/ml/input/data/train, /opt/ml/input/data/valid   channels (SM_CHANNEL_TRAIN, SM_CHANNEL_VALID)
    /opt/ml/checkpoints                                   synchronised with checkpoint s3_uri
    /opt/ml/model                                         packed into model.tar.gz after the job

Training grows the ensemble in steps of --step-iterations trees (warm_start). After every step
it writes model-<iteration>.joblib and state.json into the checkpoint folder; a new job with the same
checkpoint s3_uri continues from there and prints «resumed from checkpoint at iteration N».
The line «valid_mae=<x>;» after every step is the metric definition of the job.
"""
import argparse
import json
import os
import signal
import sys
import time

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import HistGradientBoostingRegressor

# only what is known when the trip is ordered: the metered trip_distance is not (it is counted during the trip)
FEATURES = ["pu_location_id", "do_location_id", "pickup_hour", "day_of_week", "is_weekend", "is_rush_hour",
            "is_airport_trip", "pair_median_distance", "pair_trips", "pair_hour_median_speed", "pair_hour_trips",
            "pu_borough", "do_borough"]
CATEGORICAL = ["pu_borough", "do_borough"]
TARGET = "duration_min"
BOROUGHS = ["Bronx", "Brooklyn", "EWR", "Manhattan", "N/A", "Queens", "Staten Island", "Unknown"]

stop_requested = False


def on_sigterm(signum, frame):
    # StopTrainingJob and a Spot interruption send SIGTERM and leave 120 s. The checkpoint of the
    # last finished step is already on disk; we only stop before the next step.
    global stop_requested
    stop_requested = True
    print("SIGTERM received: stopping after the current step", flush=True)


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="train.py")
    p.add_argument("--train-dir", default=os.environ.get("SM_CHANNEL_TRAIN", "/opt/ml/input/data/train"))
    p.add_argument("--valid-dir", default=os.environ.get("SM_CHANNEL_VALID", "/opt/ml/input/data/valid"))
    p.add_argument("--model-dir", default=os.environ.get("SM_MODEL_DIR", "/opt/ml/model"))
    p.add_argument("--checkpoint-dir", default="/opt/ml/checkpoints")
    p.add_argument("--max-iter", type=int, default=300)
    p.add_argument("--step-iterations", type=int, default=50)
    p.add_argument("--learning-rate", type=float, default=0.1)
    p.add_argument("--max-leaf-nodes", type=int, default=31)
    p.add_argument("--min-samples-leaf", type=int, default=20)
    p.add_argument("--l2-regularization", type=float, default=0.0)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--step-pause-seconds", type=float, default=0.0,
                   help="artificial pause after each step, only for the interruption exercise")
    return p.parse_args(argv)


def load(folder):
    frames = [pd.read_parquet(os.path.join(folder, f)) for f in sorted(os.listdir(folder)) if f.endswith(".parquet")]
    if not frames:
        sys.exit(f"no Parquet in {folder}")
    return pd.concat(frames, ignore_index=True)


def to_matrix(df):
    """The same encoding in training and evaluation: booleans as 0/1, boroughs as fixed codes."""
    x = pd.DataFrame(index=df.index)
    for col in FEATURES:
        if col in CATEGORICAL:
            x[col] = pd.Categorical(df[col], categories=BOROUGHS).codes.astype("float64")
        elif col in df:
            x[col] = df[col].astype("float64")
        else:
            x[col] = np.nan  # e.g. the lighter level has no pair_hour_* features
    return x


def save_checkpoint(model, state, folder):
    """model-<iteration>.joblib first, state.json last: state.json always points to a complete model.

    The folder is synchronised with S3 while the job runs, so no temporary files are written here.
    """
    os.makedirs(folder, exist_ok=True)
    state["model_file"] = f"model-{state['iteration']:05d}.joblib"
    joblib.dump(model, os.path.join(folder, state["model_file"]))
    with open(os.path.join(folder, "state.json"), "w", encoding="utf-8") as f:
        json.dump(state, f)


def load_checkpoint(folder):
    state_path = os.path.join(folder, "state.json")
    if not os.path.exists(state_path):
        return None, None
    with open(state_path, encoding="utf-8") as f:
        state = json.load(f)
    return joblib.load(os.path.join(folder, state["model_file"])), state


def main(argv=None):
    a = parse_args(argv)
    signal.signal(signal.SIGTERM, on_sigterm)
    np.random.seed(a.seed)
    train, valid = load(a.train_dir), load(a.valid_dir)
    x_train, y_train = to_matrix(train), train[TARGET].to_numpy()
    x_valid, y_valid = to_matrix(valid), valid[TARGET].to_numpy()
    print(json.dumps({"event": "data", "train_rows": len(train), "valid_rows": len(valid),
                      "sklearn": sklearn.__version__, "pandas": pd.__version__, "numpy": np.__version__}), flush=True)

    model, state = load_checkpoint(a.checkpoint_dir)
    if model is not None:
        print(f"resumed from checkpoint at iteration {state['iteration']}", flush=True)
    else:
        model = HistGradientBoostingRegressor(
            loss="absolute_error", learning_rate=a.learning_rate, max_leaf_nodes=a.max_leaf_nodes,
            min_samples_leaf=a.min_samples_leaf, l2_regularization=a.l2_regularization,
            categorical_features=[FEATURES.index(c) for c in CATEGORICAL],
            early_stopping=False, warm_start=True, max_iter=0, random_state=a.seed)
        state = {"iteration": 0, "history": []}

    started = time.time()
    while state["iteration"] < a.max_iter and not stop_requested:
        model.max_iter = min(state["iteration"] + a.step_iterations, a.max_iter)
        model.fit(x_train, y_train)
        state["iteration"] = model.n_iter_
        mae = float(np.mean(np.abs(model.predict(x_valid) - y_valid)))
        state["history"].append({"iteration": state["iteration"], "valid_mae": round(mae, 4)})
        save_checkpoint(model, state, a.checkpoint_dir)
        print(f"iteration={state['iteration']}; valid_mae={mae:.4f};", flush=True)
        if a.step_pause_seconds:
            time.sleep(a.step_pause_seconds)

    if stop_requested and state["iteration"] < a.max_iter:
        print(f"stopped at iteration {state['iteration']}; the checkpoint is saved", flush=True)
        return 0

    os.makedirs(a.model_dir, exist_ok=True)
    joblib.dump(model, os.path.join(a.model_dir, "model.joblib"))
    meta = {
        "features": FEATURES, "categorical": CATEGORICAL, "boroughs": BOROUGHS, "target": TARGET,
        "hyperparameters": {k: v for k, v in vars(a).items() if not k.endswith("_dir")},
        "iterations": state["iteration"], "valid_mae": state["history"][-1]["valid_mae"],
        "history": state["history"], "train_rows": len(train), "valid_rows": len(valid),
        "versions": {"sklearn": sklearn.__version__, "pandas": pd.__version__, "numpy": np.__version__,
                     "python": sys.version.split()[0]},
        "image_uri": os.environ.get("TLC_IMAGE_URI"), "training_job_name": os.environ.get("TRAINING_JOB_NAME"),
        "seconds_this_job": round(time.time() - started, 1),
    }
    with open(os.path.join(a.model_dir, "metadata.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    print(f"final valid_mae={meta['valid_mae']:.4f}; iterations={meta['iterations']};", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
