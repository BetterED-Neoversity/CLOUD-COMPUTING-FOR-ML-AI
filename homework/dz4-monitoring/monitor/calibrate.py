"""Thresholds of the monitoring alarms, calibrated on the daily windows of October-December 2024.

    python3 monitor/calibrate.py --trips data/trips --train-stats data/train_stats.json \
        --zones data/taxi_zone_lookup.csv --cbd-zones cbd_zones.json --out evidence \
        [--predictions data/v1_oct_dec.parquet] [--level corrected|m-of-n] [--resamples 5000]

A threshold is a percentile of the signal over days without a known change. Two rules:
- corrected: percentile 1 - 1/(91·m) for m features tested every day, so that all of them
  together give at most one false alarm per quarter (91 daily checks);
- m-of-n: the 99th percentile, and the alarm needs 2 of 3 days above it.
The bootstrap over days gives the interval of each threshold: with 92 days the corrected
percentile is close to the maximum, and its interval shows how little 92 days say about it.

Without --predictions only the input features are calibrated; the thresholds of prediction
PSI and of MAE on CBD need the predictions of v1 for October-December 2024 (offline scoring).

The distance input is pair_median_distance (the zone pair's median over the earlier months), the
one the model sees; the metered trip_distance is not known when the prediction is made. October
2024 has no earlier month in the folder, so its days have no value and the signal has fewer
daily windows than the hour and the borough.
"""
import argparse
import csv
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import monitor as m  # noqa: E402

FEATURES = ["pair_median_distance", "pickup_hour", "pu_borough"]
CBD_FEE_THRESHOLD = 0.01  # not calibrated: the fee does not exist before 2025-01-05
# (factor, share of rows): the shift the plan suggests, the same on every trip, a stronger one
POWER_SCENARIOS = [(1.3, 0.3), (1.3, 1.0), (1.5, 0.5)]


def completed_before(trips, cutoff):
    """Trips whose observed outcomes were available before the cutoff."""
    return trips[trips["dropoff_datetime"] < cutoff]


def baseline_from_trips(trips, zone_borough):
    """A train_stats-like baseline (Topic 4 schema) from the trips of a window.

    `trips` carries pair_median_distance (monitor.add_pair_distance); its empty values (a month without
    history) are left out of the quantiles and counted in null_share, as train_stats.json of Topic 4 does.
    Used for local runs and tests; in the cloud the job reads train_stats.json of Topic 4.
    """
    hours = trips["pickup_datetime"].dt.hour
    boroughs = trips["pu_location_id"].map(zone_borough).fillna("Unknown")

    def numeric(values):
        known = values.dropna()
        q = np.quantile(known, m.LEVELS)
        return {name: float(v) for name, v in zip(m.QUANTILES, q)} | {
            "mean": float(known.mean()), "std": float(known.std()), "null_share": float(values.isna().mean())}

    return {
        "schema_version": "1",
        "window": {"from": trips["pickup_datetime"].min().date().isoformat(),
                   "to": trips["pickup_datetime"].max().date().isoformat()},
        "rows": int(len(trips)),
        "numeric": {"pair_median_distance": numeric(trips["pair_median_distance"]), "duration_min": numeric(trips["duration_min"])},
        "categorical": {
            "pickup_hour": {str(h): float(s) for h, s in hours.value_counts(normalize=True).sort_index().items()},
            "pu_borough": {str(b): float(s) for b, s in boroughs.value_counts(normalize=True).items()},
        },
    }


def daily_psi(trips, stats, zone_borough):
    """PSI of every input feature for every day of the trips, against the baseline."""
    rows = []
    for day, group in trips.groupby(trips["pickup_datetime"].dt.date):
        boroughs = group["pu_location_id"].map(zone_borough).fillna("Unknown")
        rows.append({
            "day": day,
            "rows": len(group),
            "pair_median_distance": m.numeric_psi(stats["numeric"]["pair_median_distance"], group["pair_median_distance"]),
            "pickup_hour": m.categorical_psi(stats["categorical"]["pickup_hour"], group["pickup_datetime"].dt.hour),
            "pu_borough": m.categorical_psi(stats["categorical"]["pu_borough"], boroughs),
        })
    return pd.DataFrame(rows)


def corrected_level(features_tested, checks_per_quarter=91):
    return 1 - 1 / (checks_per_quarter * features_tested)


def threshold(values, level, resamples=5000, seed=8):
    """Empirical percentile of the daily values and its 95% bootstrap interval over days."""
    values = np.asarray(values, dtype=float)
    values = values[~np.isnan(values)]
    rng = np.random.default_rng(seed)
    point = float(np.quantile(values, level))
    boot = np.quantile(rng.choice(values, size=(resamples, len(values)), replace=True), level, axis=1)
    return point, float(np.quantile(boot, 0.025)), float(np.quantile(boot, 0.975))


def false_alarms_per_quarter(level, datapoints=1, periods=1, days=91):
    """Expected false alarms in 91 days for independent days, each above the threshold with 1 - level.

    With M of N the alarm needs at least M of the last N days above the threshold.
    """
    q = 1 - level
    p_window = sum(math.comb(periods, k) * q ** k * (1 - q) ** (periods - k) for k in range(datapoints, periods + 1))
    return days * p_window


def empirical_false_alarms(values, thr, datapoints=1, periods=1, days=91):
    """False alarms the threshold would really have raised on the calibration days, scaled to 91 days."""
    above = (np.asarray(values) > thr).astype(int)
    if len(above) < periods:
        return 0.0
    windows = np.convolve(above, np.ones(periods, dtype=int), mode="valid") >= datapoints
    starts = int(windows[0]) + int(np.sum(windows[1:] & ~windows[:-1]))
    return starts * days / len(values)


def power_test(trips, stats, thr, factor=1.3, share=0.3, seed=8):
    """Multiply pair_median_distance by `factor` in `share` of the rows of each day; does PSI cross the threshold?"""
    rng = np.random.default_rng(seed)
    rows = []
    for day, group in trips.groupby(trips["pickup_datetime"].dt.date):
        shifted = group["pair_median_distance"].to_numpy(copy=True)
        pick = rng.random(len(shifted)) < share
        shifted[pick] *= factor
        before = m.numeric_psi(stats["numeric"]["pair_median_distance"], group["pair_median_distance"])
        after = m.numeric_psi(stats["numeric"]["pair_median_distance"], shifted)
        rows.append({"day": day, "factor": factor, "share": share, "psi_before": round(before, 6),
                     "psi_after": round(after, 6), "threshold": round(thr, 6), "detected": after > thr})
    return pd.DataFrame(rows)


def prediction_reference(predictions, stats):
    """Shares of v1's predictions in the bins of duration_min of the baseline: the reference of prediction PSI."""
    edges, _ = m.quantile_bins(stats["numeric"]["duration_min"])
    return {"edges": edges, "shares": m.numeric_shares(predictions["prediction"], edges)}


def read_scores(path):
    """v1's scores from quality/score.py: y_pred and y_true become prediction and duration_min."""
    scores = pd.read_parquet(path).rename(columns={"y_pred": "prediction", "y_true": "duration_min"})
    missing = {"pickup_datetime", "pu_location_id", "do_location_id", "prediction", "duration_min"} - set(scores.columns)
    if missing:
        raise SystemExit(f"{path} lacks {sorted(missing)}: pass the parquet that quality/score.py wrote")
    scores["pickup_datetime"] = pd.to_datetime(scores["pickup_datetime"])
    return scores


def calibrate(trips, stats, zone_borough, cbd_zones, predictions=None, rule="corrected", resamples=5000):
    """Rows of calibration.csv, the daily PSI table and the prediction reference (or None)."""
    pickup = trips["pickup_datetime"]
    trips = trips[(pickup >= "2024-10-01") & (pickup < "2025-01-01")]
    daily = daily_psi(trips, stats, zone_borough)
    features = list(FEATURES)
    reference, daily_pred = None, None
    if predictions is not None:
        pickup = predictions["pickup_datetime"]
        predictions = predictions[(pickup >= "2024-10-01") & (pickup < "2025-01-01")]
        dropoff = predictions["pickup_datetime"] + pd.to_timedelta(predictions["duration_min"] * 60, unit="s").dt.round("s")
        train_window = completed_before(predictions.assign(dropoff_datetime=dropoff), "2024-12-01")
        if train_window.empty:
            raise ValueError("prediction calibration needs scores from October or November 2024")
        reference = prediction_reference(train_window, stats)
        days = []
        for day, g in predictions.groupby(predictions["pickup_datetime"].dt.date):
            cbd = g["pu_location_id"].isin(cbd_zones) | g["do_location_id"].isin(cbd_zones)
            err = (g["prediction"] - g["duration_min"]).abs()
            days.append({"day": day, "prediction": m.psi(reference["shares"], m.numeric_shares(g["prediction"], reference["edges"])),
                         "mae_cbd": float(err[cbd].mean()) if cbd.any() else float("nan")})
        daily_pred = pd.DataFrame(days)
        daily = daily.merge(daily_pred, on="day", how="left")
        features.append("prediction")

    count = len(features)
    if rule == "corrected":
        level, datapoints, periods = corrected_level(count), 1, 1
    else:
        level, datapoints, periods = 0.99, 2, 3

    rows = []
    for feature in features:
        point, low, high = threshold(daily[feature], level, resamples)
        rows.append({
            "signal": "DriftPSI", "feature": feature, "slice": "", "windows": int(daily[feature].notna().sum()), "m": count,
            "percentile": round(level, 5), "resamples": resamples, "threshold": round(point, 6),
            "threshold_low": round(low, 6), "threshold_high": round(high, 6),
            "datapoints_to_alarm": datapoints, "evaluation_periods": periods,
            "false_alarms_per_quarter": round(false_alarms_per_quarter(level, datapoints, periods), 3),
            "false_alarms_seen_per_quarter": round(empirical_false_alarms(daily[feature].dropna(), point, datapoints, periods), 3),
        })
    if daily_pred is not None:
        point, low, high = threshold(daily["mae_cbd"], level, resamples)
        rows.append({
            "signal": "MAE", "feature": "", "slice": "CBD", "windows": int(daily["mae_cbd"].notna().sum()), "m": 1,
            "percentile": round(level, 5), "resamples": resamples, "threshold": round(point, 6),
            "threshold_low": round(low, 6), "threshold_high": round(high, 6),
            "datapoints_to_alarm": datapoints, "evaluation_periods": periods,
            "false_alarms_per_quarter": round(false_alarms_per_quarter(level, datapoints, periods), 3),
            "false_alarms_seen_per_quarter": round(empirical_false_alarms(daily["mae_cbd"], point, datapoints, periods), 3),
        })
    rows.append({
        "signal": "CbdFeeShare", "feature": "", "slice": "", "windows": len(daily), "m": 1, "percentile": "",
        "resamples": "", "threshold": CBD_FEE_THRESHOLD, "threshold_low": "", "threshold_high": "",
        "datapoints_to_alarm": 1, "evaluation_periods": 1, "false_alarms_per_quarter": 0.0, "false_alarms_seen_per_quarter": 0.0,
    })
    return rows, daily, reference


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--trips", required=True, help="folder with Green trips of October-December 2024")
    p.add_argument("--train-stats", default="", help="train_stats.json of Topic 4; empty: built from October-November")
    p.add_argument("--zones", required=True)
    p.add_argument("--cbd-zones", required=True)
    p.add_argument("--predictions", default="", help="v1 scores of October-December 2024: the Parquet of quality/score.py")
    p.add_argument("--level", choices=["corrected", "m-of-n"], default="corrected")
    p.add_argument("--resamples", type=int, default=5000)
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)

    zone_borough = m.zone_boroughs(a.zones)
    cbd_zones = set(json.loads(Path(a.cbd_zones).read_text(encoding="utf-8"))["zones"])
    # the pair history comes from every month in the folder, then the window is cut
    trips = m.add_pair_distance(m.tlc_trips(m.read_frames(a.trips)))
    trips = trips[(trips["pickup_datetime"] >= "2024-10-01") & (trips["pickup_datetime"] < "2025-01-01")]
    if a.train_stats:
        stats = json.loads(Path(a.train_stats).read_text(encoding="utf-8"))
    else:
        stats = baseline_from_trips(completed_before(trips, "2024-12-01"), zone_borough)
    predictions = None
    if a.predictions:
        predictions = read_scores(a.predictions)

    rows, daily, reference = calibrate(trips, stats, zone_borough, cbd_zones, predictions, a.level, a.resamples)
    out = Path(a.out)
    write_csv(out / "calibration.csv", rows)
    daily.round(6).to_csv(out / "daily_psi.csv", index=False)
    distance = next(r for r in rows if r["feature"] == "pair_median_distance")
    december = trips[trips["pickup_datetime"] >= "2024-12-01"]
    scenarios = [power_test(december, stats, distance["threshold"], f, s) for f, s in POWER_SCENARIOS]
    pd.concat(scenarios, ignore_index=True).to_csv(out / "power_test.csv", index=False)
    if reference:
        (out / "prediction_reference.json").write_text(json.dumps(reference, indent=1), encoding="utf-8")
    print(json.dumps({"days": len(daily), "rule": a.level, "thresholds": {f"{r['signal']}:{r['feature'] or r['slice']}": r["threshold"] for r in rows}}))


if __name__ == "__main__":
    main()
