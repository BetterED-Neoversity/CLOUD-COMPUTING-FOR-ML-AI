"""Offline scoring of one model version on one window (homework 4, step 6).

Runs as a Processing job (batch transform has a quota of 0 on a new account) and locally:

    python3 quality/score.py --features data/features --model data/v1/model.tar.gz --version v1 \
        --from 2025-02-01 --to 2025-03-01 --cbd-zones cbd_zones.json --zones data/taxi_zone_lookup.csv \
        --out evidence/scores

Writes <out>/<version>_<from>_<to>.parquet (one row per trip: keys, slices, y_true, y_pred)
and <out>/<version>_<from>_<to>.json (n, MAE, p95 of one-row inference, cost per 1000).
The features are the Topic 4 feature files; the model is model.joblib of Topic 4 or 7.
"""
import argparse
import json
import tarfile
import tempfile
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

AIRPORT_ZONES = {1, 132, 138}
# Match the input contract and encoding of Topic 4's jobs/train.py.
FEATURES = {"pu_location_id", "do_location_id", "pickup_hour", "day_of_week", "is_weekend",
            "is_rush_hour", "is_airport_trip", "pair_median_distance", "pair_trips",
            "pair_hour_median_speed", "pair_hour_trips", "pu_borough", "do_borough"}
BOROUGHS = ["Bronx", "Brooklyn", "EWR", "Manhattan", "N/A", "Queens", "Staten Island", "Unknown"]


def load_model(path):
    path = Path(path)
    if path.is_dir():
        found = list(path.rglob("model.joblib")) or list(path.rglob("model.tar.gz"))
        if not found:
            raise SystemExit(f"no model.joblib or model.tar.gz under {path}")
        path = found[0]
        if path.name == "model.joblib":
            return joblib.load(path)
    if path.suffixes[-2:] == [".tar", ".gz"]:
        with tempfile.TemporaryDirectory() as tmp, tarfile.open(path) as tar:
            tar.extractall(tmp, filter="data")
            return joblib.load(next(Path(tmp).rglob("model.joblib")))
    return joblib.load(path)


def read_features(folder, start, end):
    frames = [pd.read_parquet(p) for p in sorted(Path(folder).rglob("*.parquet"))]
    if not frames:
        raise SystemExit(f"no Parquet files under {folder}")
    df = pd.concat(frames, ignore_index=True)
    df["pickup_datetime"] = pd.to_datetime(df["pickup_datetime"])
    return df[(df["pickup_datetime"] >= start) & (df["pickup_datetime"] < end)].reset_index(drop=True)


def model_input(df, model):
    columns = list(model.feature_names_in_)
    unsupported = set(columns) - FEATURES
    if unsupported:
        raise ValueError(f"model uses inputs outside the ETA request contract: {sorted(unsupported)}")
    x = df.reindex(columns=columns).copy()
    for col in ("pu_borough", "do_borough"):
        if col in x:
            x[col] = pd.Categorical(x[col], categories=BOROUGHS).codes
    return x.astype("float64")


def one_row_latency_ms(model, X, sample=200, seed=8):
    """p50 and p95 of predicting one row at a time: what the endpoint does for one request."""
    rng = np.random.default_rng(seed)
    rows = rng.choice(len(X), size=min(sample, len(X)), replace=False)
    times = []
    for i in rows:
        t0 = time.perf_counter()
        model.predict(X.iloc[[i]])
        times.append((time.perf_counter() - t0) * 1000)
    return float(np.percentile(times, 50)), float(np.percentile(times, 95))


def score(df, model, version, label, zone_borough, cbd_zones):
    X = model_input(df, model)
    t0 = time.perf_counter()
    y_pred = model.predict(X)
    batch_s = time.perf_counter() - t0
    out = pd.DataFrame({
        "pickup_datetime": df["pickup_datetime"],
        "pu_location_id": df["pu_location_id"].astype("int64"),
        "do_location_id": df["do_location_id"].astype("int64"),
        # data, not a model input: the join key to the prediction log
        "trip_distance": df["trip_distance"].astype(float),
        "version": version,
        "y_true": df[label].astype(float),
        "y_pred": y_pred.astype(float),
    })
    out["day"] = out["pickup_datetime"].dt.date.astype(str)
    out["pu_borough"] = out["pu_location_id"].map(zone_borough).fillna("Unknown")
    out["cbd"] = out["pu_location_id"].isin(cbd_zones) | out["do_location_id"].isin(cbd_zones)
    out["airport"] = out["pu_location_id"].isin(AIRPORT_ZONES) | out["do_location_id"].isin(AIRPORT_ZONES)
    return out, batch_s


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--features", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--version", required=True, help="label of the version in the outputs: v1, v2, v3")
    p.add_argument("--from", dest="start", required=True, help="first day, inclusive")
    p.add_argument("--to", dest="end", required=True, help="last day, exclusive")
    p.add_argument("--label", default="duration_min")
    p.add_argument("--zones", required=True)
    p.add_argument("--cbd-zones", required=True)
    p.add_argument("--usd-per-second", type=float, default=0.00004,
                   help="price of one second of the serverless endpoint at its memory size (price list of the day)")
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)

    zones = pd.read_csv(a.zones)
    zone_borough = dict(zip(zones["LocationID"].astype("int64"), zones["Borough"]))
    cbd_zones = set(json.loads(Path(a.cbd_zones).read_text(encoding="utf-8"))["zones"])
    model = load_model(a.model)
    df = read_features(a.features, a.start, a.end)
    scored, batch_s = score(df, model, a.version, a.label, zone_borough, cbd_zones)
    p50, p95 = one_row_latency_ms(model, model_input(df, model))

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{a.version}_{a.start}_{a.end}"
    scored.to_parquet(out / f"{stem}.parquet", index=False)
    summary = {
        "version": a.version, "from": a.start, "to": a.end, "rows": int(len(scored)),
        "mae": round(float((scored.y_pred - scored.y_true).abs().mean()), 4),
        "bias": round(float((scored.y_pred - scored.y_true).mean()), 4),
        "batch_seconds": round(batch_s, 3),
        "one_row_ms_p50": round(p50, 3), "one_row_ms_p95": round(p95, 3),
        # serverless bills the time of the request; one-row p50 stands for it here (a calculation, not a bill)
        "usd_per_1000_calculated": round(1000 * p50 / 1000 * a.usd_per_second, 6),
    }
    (out / f"{stem}.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
