"""Monitoring job of homework 4: drift, quality and the regime signal of one replay day.

Runs as the single ProcessingStep of the pipeline name("eta-monitor") on ml.t3.medium,
and locally on the same folders:

    python3 monitor/monitor.py --log data/log --trips data/trips --train-stats data/train_stats.json \
        --calibration calibration.csv --zones data/taxi_zone_lookup.csv --cbd-zones cbd_zones.json \
        --out evidence/report [--publish]

Day d is the latest complete replay day: the latest pickup date of the prediction log before the
newest one (the log already holds trips of the next replay day, so the labels of day d are all
there). --day overrides it, for example on the first day after the switch to January. The log of
Topic 6 identifies each trip by trip_id; it holds no feature values (only feature_hash), so the
hour, the borough and the label come from the TLC row. The distance the model sees is
pair_median_distance, not the metered trip_distance: the job recomputes it for every trip from
the validated trips of the months before the trip's month, by the rule of Topic 4.

Every value goes to monitoring_report.csv. Only five signals go to CloudWatch, with the
timestamp of this run, not of day d: CloudWatch makes a point older than 24 hours available
only after at least 48 hours, and an alarm would not see it in time.
"""
import argparse
import csv
import datetime as dt
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

QUANTILES = ["q01", "q05", "q25", "q50", "q75", "q95", "q99"]
LEVELS = [0.01, 0.05, 0.25, 0.50, 0.75, 0.95, 0.99]
AIRPORT_ZONES = {1, 132, 138}  # EWR, JFK, LaGuardia
EPS = 1e-4  # share given to an empty bin, so that ln(a / e) stays finite
MIN_PAIR_TRIPS = 3  # the pair median needs at least this many trips of the earlier months (Topic 4: --min-pair-trips)

# the five signals sent to CloudWatch: (signal, feature, slice)
PUBLISHED = [
    ("DriftPSI", "pair_median_distance", ""),
    ("DriftPSI", "prediction", ""),
    ("TargetPSI", "", ""),
    ("MAE", "", "CBD"),
    ("CbdFeeShare", "", ""),
]


# ------------------------------------------------------------------ PSI


def psi(expected, actual, eps=EPS):
    """Population Stability Index of two share vectors over the same bins."""
    e = np.clip(np.asarray(expected, dtype=float), eps, None)
    a = np.clip(np.asarray(actual, dtype=float), eps, None)
    e, a = e / e.sum(), a / a.sum()
    return float(np.sum((a - e) * np.log(a / e)))


def quantile_bins(stats):
    """Edges and expected shares of the bins cut by the quantiles q01…q99 of the baseline.

    Bins are (-inf, q01], (q01, q05], …, (q99, inf): the baseline shares are the differences
    of the quantile levels. Equal quantiles (a feature with many ties) merge their bins.
    """
    edges, shares, low = [], [], 0.0
    for name, level in zip(QUANTILES, LEVELS):
        value = stats[name]
        if edges and math.isclose(value, edges[-1]):
            # values equal to the edge fall into the bin that ends there: it takes this share too
            shares[-1] += level - low
        else:
            edges.append(value)
            shares.append(level - low)
        low = level
    shares.append(1.0 - low)
    return edges, shares


def numeric_shares(values, edges):
    values = np.asarray(values, dtype=float)
    values = values[~np.isnan(values)]
    if len(values) == 0:
        return [0.0] * (len(edges) + 1)
    counts = np.bincount(np.searchsorted(edges, values, side="left"), minlength=len(edges) + 1)
    return list(counts / counts.sum())


def categorical_shares(values, categories):
    """Shares of the baseline categories; values the baseline never saw go to the last bin."""
    s = pd.Series(values).astype(str)
    counts = [int((s == c).sum()) for c in categories]
    counts.append(int((~s.isin(categories)).sum()))
    total = max(sum(counts), 1)
    return [c / total for c in counts]


def numeric_psi(stats, values):
    """PSI of a numeric feature; NaN when no value is known (a day without a pair history)."""
    values = np.asarray(values, dtype=float)
    if np.isnan(values).all():
        return float("nan")
    edges, expected = quantile_bins(stats)
    return psi(expected, numeric_shares(values, edges))


def categorical_psi(shares, values):
    categories = list(shares)
    expected = [shares[c] for c in categories] + [0.0]
    return psi(expected, categorical_shares(values, categories))


# ------------------------------------------------------------------ data


def read_frames(folder, pattern_suffixes=(".parquet", ".json", ".jsonl")):
    """Every Parquet or JSON-lines file under a folder (a Processing input or a local copy)."""
    frames = []
    for path in sorted(Path(folder).rglob("*")):
        if path.suffix == ".parquet":
            frames.append(pd.read_parquet(path))
        elif path.suffix in (".json", ".jsonl") and path.name != "train_stats.json":
            frames.append(pd.read_json(path, lines=True))
    if not frames:
        sys.exit(f"no data files under {folder}")
    return pd.concat(frames, ignore_index=True)


def tlc_trips(frame):
    """TLC Green rows as the monitor uses them: the join columns, the label and the fee.

    trip_distance stays as data: it decides which rows are valid and feeds the pair history
    (add_pair_distance); no signal reads the metered distance of a trip.
    """
    out = pd.DataFrame({
        "pickup_datetime": pd.to_datetime(frame["lpep_pickup_datetime"]),
        "pu_location_id": frame["PULocationID"].astype("Int64"),
        "do_location_id": frame["DOLocationID"].astype("Int64"),
        "trip_distance": frame["trip_distance"].astype(float),
    })
    out["dropoff_datetime"] = pd.to_datetime(frame["lpep_dropoff_datetime"])
    out["duration_min"] = (out["dropoff_datetime"] - out["pickup_datetime"]).dt.total_seconds() / 60
    out["cbd_congestion_fee"] = frame["cbd_congestion_fee"].fillna(0.0) if "cbd_congestion_fee" in frame else 0.0
    keep = out["duration_min"].between(1, 180) & out["trip_distance"].between(0, 100, inclusive="right")
    keep &= out[["pu_location_id", "do_location_id"]].notna().all(axis=1)
    return out[keep].reset_index(drop=True)


def add_pair_distance(trips, min_pair_trips=MIN_PAIR_TRIPS):
    """pair_median_distance of every trip: the median trip_distance of its zone pair from trips completed before its month began.

    The same rule as add_pair_history of Topic 4 (point in time, at least min_pair_trips earlier trips,
    otherwise empty), so the monitor sees the distance the model saw. The history keeps the trips that
    pass the label hygiene of Topic 4 (distance from 0.1 mile, speed between 0.5 and 80 mph). A month with
    no earlier month in `trips` (October 2024 in the calibration) stays empty.
    """
    trips = trips.copy()
    month = trips["pickup_datetime"].dt.to_period("M")
    mph = trips["trip_distance"] / (trips["duration_min"] / 60)
    plausible = (trips["trip_distance"] >= 0.1) & mph.between(0.5, 80)
    keys = ["pu_location_id", "do_location_id"]
    trips["pair_median_distance"] = np.nan
    for current in sorted(month.unique()):
        history = trips[plausible & (trips["dropoff_datetime"] < current.start_time)]
        pair = history.groupby(keys)["trip_distance"].agg(["median", "count"])
        pair = pair.loc[pair["count"] >= min_pair_trips, "median"]
        rows = month == current
        index = pd.MultiIndex.from_frame(trips.loc[rows, keys])
        trips.loc[rows, "pair_median_distance"] = pair.reindex(index).to_numpy()
    return trips


def with_trip_keys(log):
    """Keep replay rows whose trip IDs can be matched to the TLC labels."""
    if "source" not in log:
        raise ValueError("prediction log must include a source column")
    log = log.loc[log["source"].eq("replay")]
    keys = log["trip_id"].astype("string").str.extract(
        r"^(?P<pickup_datetime>[^|]+)\|(?P<pu_location_id>\d{1,3})\|(?P<do_location_id>\d{1,3})\|[^|]+$"
    )
    keys["pickup_datetime"] = pd.to_datetime(
        keys["pickup_datetime"], errors="coerce", format="ISO8601", utc=True
    ).dt.tz_localize(None)
    keys = keys.dropna()
    keys = keys.astype({"pu_location_id": "int64", "do_location_id": "int64"})
    return log.join(keys, how="inner")


def latest_complete_day(log):
    """The last replay day that is complete: the latest pickup date of the log before the newest one.

    The newest date is the day the replay is sending now. Days are taken from the log, not by
    subtracting one: after the switch from 30 December to 3 January the day before 3 January in
    the log is 30 December, and 31 December - 2 January were never replayed.
    """
    days = sorted(set(pd.to_datetime(log["pickup_datetime"]).dt.date))
    if len(days) < 2:
        sys.exit(f"the log holds only {days[0] if days else 'no day'}: no replay day is complete yet, "
                 "run again tomorrow or pass --day")
    return days[-2]


def join_day(log, trips, day):
    """Predictions of day d with the TLC row of the very trip the service answered: features and label.

    `trips` carries pair_median_distance (add_pair_distance over all months), so the history of earlier
    months is already in it when only day d is kept here.
    """
    key = ["pickup_datetime", "pu_location_id", "do_location_id"]
    log = log[log["pickup_datetime"].dt.date == day].drop(columns=["pair_median_distance"], errors="ignore")
    trips = trips[trips["pickup_datetime"].dt.date == day]
    # two TLC trips with the same time and zones cannot be told apart: drop them rather than guess
    trips = trips.drop_duplicates(key, keep=False)
    return log.merge(trips[key + ["pair_median_distance", "duration_min", "cbd_congestion_fee"]], on=key, how="inner")


# ------------------------------------------------------------------ signals


def slices(frame, zone_borough, cbd_zones):
    pu, do = frame["pu_location_id"], frame["do_location_id"]
    return {
        "all": pd.Series(True, index=frame.index),
        "CBD": pu.isin(cbd_zones) | do.isin(cbd_zones),
        "Manhattan": pu.map(zone_borough).eq("Manhattan"),
        "airport": pu.isin(AIRPORT_ZONES) | do.isin(AIRPORT_ZONES),
    }


def day_signals(joined, train_stats, zone_borough, cbd_zones, prediction_reference=None):
    """All signals of one day as (signal, feature, slice, value)."""
    rows = []
    numeric = train_stats["numeric"]
    categorical = train_stats["categorical"]
    hours = pd.to_datetime(joined["pickup_datetime"]).dt.hour
    boroughs = joined["pu_location_id"].map(zone_borough).fillna("Unknown")

    rows.append(("DriftPSI", "pair_median_distance", "",
                 numeric_psi(numeric["pair_median_distance"], joined["pair_median_distance"])))
    if "pickup_hour" in categorical:
        rows.append(("DriftPSI", "pickup_hour", "", categorical_psi(categorical["pickup_hour"], hours)))
    rows.append(("DriftPSI", "pu_borough", "", categorical_psi(categorical["pu_borough"], boroughs)))
    if prediction_reference:
        rows.append(("DriftPSI", "prediction", "", psi(prediction_reference["shares"],
                                                        numeric_shares(joined["prediction"], prediction_reference["edges"]))))
    rows.append(("TargetPSI", "", "", numeric_psi(numeric["duration_min"], joined["duration_min"])))

    error = joined["prediction"] - joined["duration_min"]
    for name, mask in slices(joined, zone_borough, cbd_zones).items():
        n = int(mask.sum())
        rows.append(("Rows", "", name, float(n)))
        rows.append(("MAE", "", name, float(error[mask].abs().mean()) if n else float("nan")))
        rows.append(("Bias", "", name, float(error[mask].mean()) if n else float("nan")))
    rows.append(("CbdFeeShare", "", "", float((joined["cbd_congestion_fee"] > 0).mean()) if len(joined) else 0.0))
    return rows


def read_thresholds(path):
    if not path or not Path(path).exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return {(r["signal"], r["feature"], r["slice"]): float(r["threshold"]) for r in csv.DictReader(f) if r["threshold"]}


def report_rows(day, published_at, signals, model_version, thresholds):
    out = []
    for signal, feature, slice_, value in signals:
        key = (signal, feature, slice_)
        out.append({
            "day": day.isoformat(),
            "published_at": published_at.isoformat().replace("+00:00", "Z"),
            "signal": signal,
            "feature": feature,
            "slice": slice_,
            "model_version": model_version,
            "value": "" if value is None or (isinstance(value, float) and math.isnan(value)) else round(value, 6),
            "threshold": thresholds.get(key, ""),
            "published": key in PUBLISHED,
        })
    return out


# ------------------------------------------------------------------ CloudWatch


def metric_data(rows, published_at):
    """PutMetricData items for the five published signals, timestamped with this run."""
    items = []
    for r in rows:
        if not r["published"] or r["value"] == "":
            continue
        dims = []
        if r["feature"]:
            dims.append({"Name": "Feature", "Value": r["feature"]})
        if r["slice"]:
            dims.append({"Name": "Slice", "Value": r["slice"]})
        item = {"MetricName": r["signal"], "Timestamp": published_at, "Value": float(r["value"]), "Unit": "None"}
        if dims:
            item["Dimensions"] = dims
        items.append(item)
    return items


def publish(client, namespace, items):
    if items:
        client.put_metric_data(Namespace=namespace, MetricData=items)
    return len(items)


# ------------------------------------------------------------------ main


def zone_boroughs(path):
    zones = pd.read_csv(path)
    return dict(zip(zones["LocationID"].astype("int64"), zones["Borough"]))


def main(argv=None, cloudwatch=None, now=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--log", required=True, help="folder with the prediction log (Parquet or JSON lines)")
    p.add_argument("--trips", required=True, help="folder with validated Green trips (TLC columns)")
    p.add_argument("--train-stats", required=True, help="train_stats.json of Topic 4, or a folder with it")
    p.add_argument("--calibration", default="", help="calibration.csv with the thresholds")
    p.add_argument("--reference", default="", help="prediction_reference.json from the calibration")
    p.add_argument("--zones", required=True, help="taxi_zone_lookup.csv")
    p.add_argument("--cbd-zones", required=True, help="cbd_zones.json: zones of the congestion relief zone")
    p.add_argument("--day", default="", help="YYYY-MM-DD; latest or empty: the latest complete replay day")
    p.add_argument("--out", required=True, help="output folder of monitoring_report.csv")
    p.add_argument("--publish", action="store_true", help="send the five signals to CloudWatch")
    p.add_argument("--namespace", default=os.environ.get("MONITOR_NAMESPACE", "tlc/eta-monitor"))
    a = p.parse_args(argv)

    stats_path = Path(a.train_stats)
    if stats_path.is_dir():
        stats_path = next(stats_path.rglob("train_stats.json"))
    train_stats = json.loads(stats_path.read_text(encoding="utf-8"))
    cbd_zones = set(json.loads(Path(a.cbd_zones).read_text(encoding="utf-8"))["zones"])
    reference = json.loads(Path(a.reference).read_text(encoding="utf-8")) if a.reference and Path(a.reference).exists() else None

    log = with_trip_keys(read_frames(a.log))
    trips = add_pair_distance(tlc_trips(read_frames(a.trips)))
    day = latest_complete_day(log) if a.day in ("", "latest") else dt.date.fromisoformat(a.day)
    joined = join_day(log, trips, day)
    if joined.empty:
        sys.exit(f"no predictions of {day} matched a TLC trip: check the log and the trips folder")

    published_at = now or dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    versions = (joined["model_version"].astype("string").fillna("").value_counts()
                if "model_version" in joined else pd.Series(dtype=int))
    model_version = "mixed" if len(versions) > 1 else next(iter(versions.index), "")
    signals = day_signals(joined, train_stats, zone_boroughs(a.zones), cbd_zones, reference)
    rows = report_rows(day, published_at, signals, model_version, read_thresholds(a.calibration))

    out = Path(a.out) / f"day={day.isoformat()}"
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "monitoring_report.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    sent = 0
    if a.publish:
        if cloudwatch is None:
            import boto3

            cloudwatch = boto3.client("cloudwatch")
        sent = publish(cloudwatch, a.namespace, metric_data(rows, published_at))
    print(json.dumps({"day": day.isoformat(), "rows": len(joined), "signals": len(rows), "published": sent,
                      "namespace": a.namespace if a.publish else None, "model_version_counts": versions.to_dict()}))
    return rows


if __name__ == "__main__":
    main()
