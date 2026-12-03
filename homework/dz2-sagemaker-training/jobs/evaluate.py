"""Evaluation job of homework 2: candidate vs naive baseline (and the previous run) -> verdict.

ScriptProcessor (SDK v3, ml.t3.medium, image tlc-prep:processing) uploads this file. Inputs:
    /opt/ml/processing/input/features/test/                  test features (--test), with baseline_distance and baseline_speed_mph
    /opt/ml/processing/input/model/model.tar.gz              the candidate (--model)
    /opt/ml/processing/input/previous/model.tar.gz           optional: the previous run (--previous)
    --trainset <file>                                        optional: training-set manifest of Topic 7 (test window)
The training cost is --train-cost-usd (the launcher) or --billable-seconds × count / 3600 × price
(a pipeline step of Topic 7).
Outputs in /opt/ml/processing/output/evaluation/ (uploaded to models/<run>/):
    evaluation.json, predictions.parquet
The test window comes from --test-from/--test-to, so the pipeline of Topic 7 reuses the same job.
"""
import argparse
import datetime as dt
import json
import os
import tarfile
import tempfile
import time

import joblib
import numpy as np
import pandas as pd

AIRPORT_ZONES = (1, 132, 138)


def log(event, **fields):
    print(json.dumps({"job": "evaluate", "event": event, **fields}, default=str, ensure_ascii=False), flush=True)


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="evaluate.py")
    p.add_argument("--input-dir", default="/opt/ml/processing/input")
    p.add_argument("--output-dir", "--out", dest="output_dir", default="/opt/ml/processing/output/evaluation")
    p.add_argument("--test", default=None, help="default: <input-dir>/features/test")
    p.add_argument("--model", default=None, help="default: <input-dir>/model/model.tar.gz")
    p.add_argument("--previous", default=None, help="default: <input-dir>/previous/model.tar.gz when it exists")
    p.add_argument("--trainset", default=None, help="training-set manifest of Topic 7: the test window and the data reference")
    p.add_argument("--test-from", default="2025-01-01")
    p.add_argument("--test-to", default="2025-01-24")
    p.add_argument("--bootstrap-resamples", type=int, default=1000)
    p.add_argument("--confidence", type=float, default=0.95)
    p.add_argument("--non-inferiority-minutes", type=float, default=0.05)
    p.add_argument("--min-slice-rows", type=int, default=200)
    p.add_argument("--max-artifact-bytes", type=int, default=50_000_000)
    p.add_argument("--max-latency-ratio", type=float, default=1.2)
    p.add_argument("--latency-batch-rows", type=int, default=2000)
    p.add_argument("--latency-rounds", type=int, default=15)
    p.add_argument("--train-cost-usd", type=float, default=None)
    p.add_argument("--billable-seconds", type=float, default=None)
    p.add_argument("--instance-count", type=int, default=1)
    p.add_argument("--price-per-hour", type=float, default=0.115, help="ml.m5.large training, us-east-1")
    p.add_argument("--train-budget-usd", type=float, default=0.10)
    p.add_argument("--cost-json", default="{}", help="details of the cost: instance, seconds, price")
    p.add_argument("--model-json", default="{}", help="training job, model uri, image, hyperparameters")
    p.add_argument("--previous-json", default="null")
    p.add_argument("--dataset-manifest-json", default="[]")
    p.add_argument("--context-file", default=None,
                   help="JSON with cost, model, previous and dataset_manifest; replaces the four *-json arguments "
                        "(SageMaker takes at most 256 characters in each argument)")
    p.add_argument("--seed", type=int, default=42)
    a = p.parse_args(argv)
    if a.context_file:
        with open(a.context_file, encoding="utf-8") as f:
            ctx = json.load(f)
        a.cost_json, a.model_json = json.dumps(ctx.get("cost", {})), json.dumps(ctx.get("model", {}))
        a.previous_json, a.dataset_manifest_json = json.dumps(ctx.get("previous")), json.dumps(ctx.get("dataset_manifest", []))
    return a


def read_split(folder):
    return pd.concat([pd.read_parquet(os.path.join(folder, f)) for f in sorted(os.listdir(folder))
                      if f.endswith(".parquet")], ignore_index=True)


def load_model(tar_path):
    """model.tar.gz of a training job -> (estimator, metadata, size in bytes)."""
    folder = tempfile.mkdtemp()
    with tarfile.open(tar_path) as tar:
        tar.extractall(folder, filter="data")
    with open(os.path.join(folder, "metadata.json"), encoding="utf-8") as f:
        meta = json.load(f)
    return joblib.load(os.path.join(folder, "model.joblib")), meta, os.path.getsize(tar_path)


def to_matrix(df, meta):
    """The encoding of train.py, driven by the model's own metadata."""
    x = pd.DataFrame(index=df.index)
    for col in meta["features"]:
        if col in meta["categorical"]:
            x[col] = pd.Categorical(df[col], categories=meta["boroughs"]).codes.astype("float64")
        elif col in df:
            x[col] = df[col].astype("float64")
        else:
            x[col] = np.nan
    return x


def baseline_predict(df):
    """Naive ETA: the pair's median distance / the median speed of (pickup zone, dropoff zone, hour), falling
    back to the hour and to the overall median. The features job computed both from the trips before the
    test window (columns baseline_distance and baseline_speed_mph), so this job needs only the test rows.
    The baseline, like the model, uses only what is known when the trip is ordered: not the metered trip_distance."""
    return (df["baseline_distance"] / df["baseline_speed_mph"] * 60.0).to_numpy()


def paired_bootstrap(err_a, err_b, resamples, confidence, seed):
    """CI of mean(err_a) - mean(err_b) over trips resampled with replacement, the same rows for both."""
    rng = np.random.default_rng(seed)
    diff = err_a - err_b
    n, means = len(diff), []
    for start in range(0, resamples, 100):  # chunks keep memory small on ml.t3.medium
        idx = rng.integers(0, n, size=(min(100, resamples - start), n))
        means.append(diff[idx].mean(axis=1))
    means = np.concatenate(means)
    tail = (1 - confidence) / 2
    return {"mean": round(float(diff.mean()), 4), "low": round(float(np.quantile(means, tail)), 4),
            "high": round(float(np.quantile(means, 1 - tail)), 4), "level": confidence, "resamples": resamples}


def slice_metrics(test, err_c, err_b, min_rows):
    slices = []
    columns = {"pu_borough": test["pu_borough"].astype(str), "rush_hour": test["is_rush_hour"].astype(str),
               "cbd_trip": test["is_cbd_trip"].astype(str), "airport_trip": test["is_airport_trip"].astype(str)}
    for name, values in columns.items():
        for value in sorted(values.unique()):
            mask = (values == value).to_numpy()
            n = int(mask.sum())
            slices.append({"slice": name, "value": value, "n": n,
                           "mae_candidate": round(float(err_c[mask].mean()), 4),
                           "mae_baseline": round(float(err_b[mask].mean()), 4),
                           "decides": n >= min_rows})
    return slices


def median_latency(predictors, batch, rounds):
    """Median seconds of predict() on the same batch, the predictors measured in turn within each round.

    ml.t3 instances are burstable: CPU credits change speed over minutes, so only measurements taken
    alternately in the same job are comparable.
    """
    times = {name: [] for name in predictors}
    for _ in range(rounds):
        for name, fn in predictors.items():
            t0 = time.perf_counter()
            fn(batch)
            times[name].append(time.perf_counter() - t0)
    return {name: float(np.median(v)) for name, v in times.items()}


def compare_with_previous(a, test, y, err_c, previous_path):
    """Bootstrap CI and the latency ratio against the previous run; None when there is none."""
    # TODO(B): load the previous model, predict the test window, paired bootstrap of err_c - err_prev, and the predictor to time


def decide(gates):
    """verdict and reasons from the gates: pass only when every deciding gate passed."""
    # TODO(A): verdict = "pass" when every gate with decides=True passed, else "fail"; reasons = one line "<gate name>: <its note>" per failed deciding gate
    raise NotImplementedError("TODO(A): verdict and reasons from the gates")


def build_gates(a, ci_base, prev, slices, artifact_bytes, latency_ratio):
    gates = [
        {"name": "better_than_baseline", "passed": ci_base["high"] < 0, "decides": True,
         "value": ci_base["high"], "threshold": "< 0",
         "note": f"верхня межа інтервалу різниці MAE з базовою лінією {ci_base['high']} хв, має бути < 0"},
        {"name": "slices_vs_baseline", "decides": True, "threshold": f"MAE кандидата ≤ MAE базової лінії на зрізах з n ≥ {a.min_slice_rows}",
         "value": [f"{s['slice']}={s['value']}" for s in slices if s["decides"] and s["mae_candidate"] > s["mae_baseline"]]},
        {"name": "artifact_size", "passed": artifact_bytes <= a.max_artifact_bytes, "decides": True,
         "value": artifact_bytes, "threshold": a.max_artifact_bytes,
         "note": f"model.tar.gz {artifact_bytes} байт, поріг {a.max_artifact_bytes}"},
        {"name": "training_cost", "passed": a.train_cost_usd <= a.train_budget_usd, "decides": True,
         "value": a.train_cost_usd, "threshold": a.train_budget_usd,
         "note": f"вартість тренування ${a.train_cost_usd:.4f}, бюджет ${a.train_budget_usd:.2f}"},
    ]
    gates[1]["passed"] = not gates[1]["value"]
    gates[1]["note"] = "кандидат гірший за базову лінію на зрізах: " + ", ".join(gates[1]["value"])
    if prev is None:
        gates += [
            {"name": "not_worse_than_previous", "passed": True, "decides": False, "value": None,
             "threshold": f"<= {a.non_inferiority_minutes}", "note": "немає попереднього запуску"},
            {"name": "latency_vs_previous", "passed": True, "decides": False, "value": None,
             "threshold": a.max_latency_ratio, "note": "немає попереднього запуску"},
        ]
    else:
        gates += [
            {"name": "not_worse_than_previous", "passed": prev["ci"]["high"] <= a.non_inferiority_minutes, "decides": True,
             "value": prev["ci"]["high"], "threshold": f"<= {a.non_inferiority_minutes}",
             "note": f"верхня межа інтервалу різниці MAE з попереднім запуском {prev['ci']['high']} хв, допуск {a.non_inferiority_minutes}"},
            {"name": "latency_vs_previous", "passed": latency_ratio <= a.max_latency_ratio, "decides": True,
             "value": round(latency_ratio, 3), "threshold": a.max_latency_ratio,
             "note": f"латентність кандидата {latency_ratio:.2f} × попереднього запуску, поріг {a.max_latency_ratio}"},
        ]
    return gates


def main(argv=None):
    a = parse_args(argv)
    os.makedirs(a.output_dir, exist_ok=True)
    trainset = None
    if a.trainset:
        with open(a.trainset, encoding="utf-8") as f:
            trainset = json.load(f)
        a.test_from, a.test_to = trainset["roles"]["test"]["from"], trainset["roles"]["test"]["to"]
    if a.train_cost_usd is None:
        if a.billable_seconds is None:
            raise SystemExit("give --train-cost-usd or --billable-seconds")
        a.train_cost_usd = round(a.billable_seconds * a.instance_count / 3600 * a.price_per_hour, 6)
        a.cost_json = json.dumps({"billable_seconds": a.billable_seconds, "instance_count": a.instance_count,
                                  "price_per_hour": a.price_per_hour, **json.loads(a.cost_json)})
    test = read_split(a.test or os.path.join(a.input_dir, "features", "test"))
    start, end = pd.Timestamp(a.test_from), pd.Timestamp(a.test_to) + pd.Timedelta(days=1)
    test = test[(test["pickup_datetime"] >= start) & (test["pickup_datetime"] < end)].reset_index(drop=True)
    holdout = (test["pickup_datetime"] >= pd.Timestamp("2025-01-25")) & (test["pickup_datetime"] < pd.Timestamp("2025-02-01"))
    if holdout.any():
        raise SystemExit("the test window reaches 25-31 January 2025, the replay holdout of Topic 6")
    log("data", test_rows=len(test), test_from=a.test_from, test_to=a.test_to)

    model, meta, artifact_bytes = load_model(a.model or os.path.join(a.input_dir, "model", "model.tar.gz"))
    y = test["duration_min"].to_numpy()
    y_cand = model.predict(to_matrix(test, meta))
    y_base = baseline_predict(test)
    err_c, err_b = np.abs(y_cand - y), np.abs(y_base - y)
    ci_base = paired_bootstrap(err_c, err_b, a.bootstrap_resamples, a.confidence, a.seed)
    prev = compare_with_previous(a, test, y, err_c, a.previous or os.path.join(a.input_dir, "previous", "model.tar.gz"))

    batch = test.sample(n=min(a.latency_batch_rows, len(test)), random_state=a.seed)
    predictors = {"candidate": lambda df: model.predict(to_matrix(df, meta)), "baseline": baseline_predict}
    if prev:
        predictors["previous"] = prev["predict"]
    lat = median_latency(predictors, batch, a.latency_rounds)
    ratio_prev = lat["candidate"] / lat["previous"] if prev else None
    slices = slice_metrics(test, err_c, err_b, a.min_slice_rows)
    gates = build_gates(a, ci_base, prev, slices, artifact_bytes, ratio_prev if ratio_prev else 0.0)
    verdict, reasons = decide(gates)

    evaluation = {
        "schema_version": "1",
        "verdict": verdict,
        "reasons": reasons,
        "gates": gates,
        "metrics": {
            "overall": {"n": int(len(test)), "mae_candidate": round(float(err_c.mean()), 4),
                        "mae_baseline": round(float(err_b.mean()), 4),
                        "mae_previous": prev["mae"] if prev else None,
                        "rmse_candidate": round(float(np.sqrt(np.mean((y_cand - y) ** 2))), 4),
                        "median_ae_candidate": round(float(np.median(err_c)), 4)},
            "slices": slices,
        },
        "baseline_diff_ci": ci_base,
        "previous_diff_ci": prev["ci"] if prev else None,
        "latency_relative": {"vs_previous": round(ratio_prev, 3) if ratio_prev else None,
                             "vs_baseline": round(lat["candidate"] / lat["baseline"], 3),
                             "batch_rows": int(len(batch)), "rounds": a.latency_rounds,
                             "median_seconds": {k: round(v, 5) for k, v in lat.items()}},
        "artifact_bytes": artifact_bytes,
        "cost_usd": {"training": a.train_cost_usd, **json.loads(a.cost_json)},
        "test_window": {"from": a.test_from, "to": a.test_to},
        "dataset_manifest": json.loads(a.dataset_manifest_json),
        "trainset": {k: trainset.get(k) for k in ("trainset_id", "new_month")} if trainset else None,
        "model": {**json.loads(a.model_json), "hyperparameters": meta["hyperparameters"],
                  "seed": meta["hyperparameters"].get("seed"), "valid_mae": meta["valid_mae"], "versions": meta["versions"]},
        "previous_model": json.loads(a.previous_json),
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    with open(os.path.join(a.output_dir, "evaluation.json"), "w", encoding="utf-8") as f:
        json.dump(evaluation, f, indent=2, ensure_ascii=False)

    out = test[["pickup_datetime", "pu_location_id", "do_location_id", "pu_borough", "do_borough", "pickup_hour",
                "day_of_week", "trip_distance", "pair_median_distance", "is_rush_hour", "is_airport_trip", "is_cbd_trip"]].copy()
    out.insert(0, "trip_id", out["pickup_datetime"].dt.strftime("%Y-%m-%dT%H:%M:%S") + "|" + out["pu_location_id"].astype(str)
               + "|" + out["do_location_id"].astype(str) + "|" + out.index.astype(str))
    out["y_true"], out["y_pred"], out["y_baseline"] = y, y_cand, y_base
    out["y_previous"] = prev["y_pred"] if prev else np.nan
    out["model_training_job"] = json.loads(a.model_json).get("training_job_name", "local")
    out.to_parquet(os.path.join(a.output_dir, "predictions.parquet"), index=False)
    log("done", verdict=verdict, reasons=reasons, mae_candidate=evaluation["metrics"]["overall"]["mae_candidate"],
        mae_baseline=evaluation["metrics"]["overall"]["mae_baseline"])


if __name__ == "__main__":
    main()
