"""Compare two versions of the model (homework 3, step 4).

    python compare/compare.py fetch   --arn <ARN> --out data/models/current
    python compare/compare.py offline --current data/models/current --candidate data/models/candidate --day 2025-01-25

offline  both versions answer the same trips of one day of 25-31 January 2025 locally
         (InferenceSpec in Mode.IN_PROCESS, the same code as the endpoint): a paired comparison,
         the difference of MAE with a paired bootstrap interval. Both levels, and the quality
         part of the shadow strategy (shadow answers are dropped without Data Capture).

25-31 January 2025 was never used before Topic 6: Topic 4's out-of-time test ends on 24 January.
Labels come from data/replay/labels/ (scripts/replay_data.py); the endpoint never sees them.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import local_spec  # noqa: E402

FEATURES = ["pu_location_id", "do_location_id", "pickup_hour", "day_of_week", "is_weekend", "is_rush_hour",
            "is_airport_trip", "pair_median_distance", "pair_trips", "pair_hour_median_speed", "pair_hour_trips",
            "pu_borough", "do_borough"]
WINDOW = ("2025-01-25", "2025-01-31")


def bootstrap_mae(errors, n=2000, seed=42):
    """MAE and its 95% percentile interval from resampled trips."""
    errors = np.abs(np.asarray(errors, dtype=float))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(errors), size=(n, len(errors)))
    means = errors[idx].mean(axis=1)
    return {"mae": round(float(errors.mean()), 3), "ci95": [round(float(np.quantile(means, q)), 3) for q in (0.025, 0.975)],
            "n": int(len(errors))}


def paired_bootstrap(err_current, err_candidate, n=2000, seed=42):
    """Difference MAE(candidate) - MAE(current) on the SAME trips: resample trips, keep pairs together."""
    a, b = np.abs(np.asarray(err_current, dtype=float)), np.abs(np.asarray(err_candidate, dtype=float))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(a), size=(n, len(a)))
    diffs = b[idx].mean(axis=1) - a[idx].mean(axis=1)
    lo, hi = (float(np.quantile(diffs, q)) for q in (0.025, 0.975))
    return {"diff_mae": round(float(b.mean() - a.mean()), 3), "ci95": [round(lo, 3), round(hi, 3)], "n": int(len(a)),
            "verdict": "candidate better" if hi < 0 else "candidate worse" if lo > 0 else "no significant difference"}


def independent_bootstrap(err_a, err_b, n=2000, seed=42):
    """Difference of MAE of two DIFFERENT samples (A/B): resample each group on its own."""
    a, b = np.abs(np.asarray(err_a, dtype=float)), np.abs(np.asarray(err_b, dtype=float))
    rng = np.random.default_rng(seed)
    ma = a[rng.integers(0, len(a), size=(n, len(a)))].mean(axis=1)
    mb = b[rng.integers(0, len(b), size=(n, len(b)))].mean(axis=1)
    diffs = mb - ma
    lo, hi = (float(np.quantile(diffs, q)) for q in (0.025, 0.975))
    return {"diff_mae": round(float(b.mean() - a.mean()), 3), "ci95": [round(lo, 3), round(hi, 3)],
            "n": [int(len(a)), int(len(b))],
            "verdict": "candidate better" if hi < 0 else "candidate worse" if lo > 0 else "no significant difference"}


def check_window(day):
    if not (WINDOW[0] <= day <= WINDOW[1]):
        raise SystemExit(f"{day} is outside 25-31 January 2025: other days were seen by training or the test of Topic 4")


def load_day(replay_dir, day):
    import gzip

    with gzip.open(Path(replay_dir) / "days" / f"{day}.jsonl.gz", "rt", encoding="utf-8") as f:
        trips = pd.DataFrame([json.loads(line) for line in f])
    labels = pd.read_parquet(Path(replay_dir) / "labels" / f"{day}.parquet")
    # the slice features are in the day file already; the labels add the target and the CBD flag
    return trips.merge(labels[["trip_id", "duration_min", "is_cbd_trip"]], on="trip_id", how="inner")


def predict(model_dir, trips, allow_joblib, direct=False):
    """Predictions of one version: the local endpoint of ModelBuilder (IN_PROCESS) or the spec directly."""
    payload = {"instances": trips[FEATURES].replace({np.nan: None}).to_dict(orient="records")}
    if direct:
        spec = local_spec.make_spec(allow_joblib)
        return np.asarray(spec.invoke(payload, spec.load(model_dir))["predictions"])
    # a copy: the SDK writes its own files next to the model
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(model_dir, tmp, dirs_exist_ok=True)
        sample = {"instances": payload["instances"][:1]}
        endpoint = local_spec.in_process(tmp, sample, allow_joblib)
        try:
            body = endpoint.invoke(body=payload).body
        finally:
            # the local server always listens on the same port: stop it before the next version,
            # or the second «endpoint» silently answers with the first model
            endpoint.in_process_mode_obj.destroy_server()
    body = body if isinstance(body, dict) else json.loads(body)
    return np.asarray(body["predictions"])


def offline(current_dir, candidate_dir, replay_dir, day, allow_joblib=False, direct=False):
    check_window(day)
    trips = load_day(replay_dir, day)
    y = trips["duration_min"].to_numpy()
    pred_current = predict(current_dir, trips, allow_joblib, direct)
    pred_candidate = predict(candidate_dir, trips, allow_joblib, direct)
    err_current, err_candidate = pred_current - y, pred_candidate - y
    slices = {}
    for col in ("pu_borough", "is_rush_hour", "is_airport_trip", "is_cbd_trip"):
        for value, part in trips.groupby(col):
            mask = trips.index.isin(part.index)
            if mask.sum() >= 30:
                slices[f"{col}={value}"] = {"n": int(mask.sum()),
                                            "mae_current": round(float(np.abs(err_current[mask]).mean()), 3),
                                            "mae_candidate": round(float(np.abs(err_candidate[mask]).mean()), 3)}
    # the fallback without a real-time quota: an A/B split 50/50 by a hash of trip_id, each trip
    # answered by one version only, so the interval is the independent one
    to_candidate = np.array([int(hashlib.sha256(t.encode()).hexdigest(), 16) % 2 == 1 for t in trips["trip_id"]])
    return {"strategy": "offline paired", "day": day, "trips": int(len(trips)),
            "current": bootstrap_mae(err_current), "candidate": bootstrap_mae(err_candidate),
            "paired": paired_bootstrap(err_current, err_candidate),
            "ab_by_hash": independent_bootstrap(err_current[~to_candidate], err_candidate[to_candidate]),
            "slices": slices, "mode": "direct" if direct else "Mode.IN_PROCESS"}


def fetch(sm, s3, arn, out):
    """Download and unpack model.tar.gz of a version (its ModelDataUrl in the registry)."""
    package = sm.describe_model_package(ModelPackageName=arn)
    url = package["InferenceSpecification"]["Containers"][0]["ModelDataUrl"]
    bucket, key = url.removeprefix("s3://").split("/", 1)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    archive = out / "model.tar.gz"
    s3.download_file(bucket, key, str(archive))
    with tarfile.open(archive) as tar:
        tar.extractall(out, filter="data")  # no absolute paths, no links outside the folder
    archive.unlink()
    (out / "package.json").write_text(json.dumps({"model_package_arn": arn, "model_data_url": url,
                                                  "approval": package["ModelApprovalStatus"]}, indent=1) + "\n")
    return sorted(p.name for p in out.iterdir())


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--arn", required=True)
    f.add_argument("--out", required=True)
    o = sub.add_parser("offline")
    o.add_argument("--current", required=True)
    o.add_argument("--candidate", required=True)
    o.add_argument("--day", default="2025-01-25")
    o.add_argument("--direct", action="store_true", help="call the InferenceSpec without the local endpoint")
    o.add_argument("--replay", default="data/replay")
    o.add_argument("--out", default=None)
    o.add_argument("--allow-joblib", action="store_true", help="the version has only model.joblib (a pickle)")
    a = p.parse_args(argv)
    if a.cmd == "fetch":
        import boto3

        print(fetch(boto3.client("sagemaker"), boto3.client("s3"), a.arn, a.out))
        return
    handlers = {"offline": lambda: offline(a.current, a.candidate, a.replay, a.day, a.allow_joblib, a.direct)}
    result = handlers[a.cmd]()
    out = Path(a.out or f"evidence/comparison_{a.cmd}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "slices"}, indent=2))


if __name__ == "__main__":
    os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    main()
