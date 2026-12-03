"""Quality report of homework 4, step 6: slices with bootstrap intervals and a paired comparison of versions.

    python3 quality/compare.py slices  --scores evidence/scores/v1_2024-12-01_2025-02-01.parquet --out evidence/quality
    python3 quality/compare.py versions --scores evidence/scores/v1_2025-02-01_2025-03-01.parquet \
        evidence/scores/v2_2025-02-01_2025-03-01.parquet evidence/scores/v3_2025-02-01_2025-03-01.parquet --out evidence/quality

slices: MAE and bias of one version by day, borough, zone and CBD, with 95% intervals.
versions: every pair on the same trips (paired bootstrap of the MAE difference, overall and on CBD).
Compare versions only on a window none of them saw in training: February 2025 for v1, v2
and v3 (the README holds the table of their training windows).
"""
import argparse
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

# trip_distance is data here: with the trip time and zones it identifies a scored trip
KEY = ["pickup_datetime", "pu_location_id", "do_location_id", "trip_distance"]


def bootstrap_mae(errors, resamples=2000, seed=8):
    """MAE and its 95% percentile interval."""
    e = np.abs(np.asarray(errors, dtype=float))
    if len(e) == 0:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(e), size=(resamples, len(e)))
    boot = e[idx].mean(axis=1)
    return float(e.mean()), float(np.quantile(boot, 0.025)), float(np.quantile(boot, 0.975))


def paired_diff(err_a, err_b, resamples=2000, seed=8):
    """MAE(a) - MAE(b) on the same rows and its 95% interval: one resample of rows serves both."""
    a, b = np.abs(np.asarray(err_a, dtype=float)), np.abs(np.asarray(err_b, dtype=float))
    if len(a) == 0:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(a), size=(resamples, len(a)))
    boot = a[idx].mean(axis=1) - b[idx].mean(axis=1)
    return float(a.mean() - b.mean()), float(np.quantile(boot, 0.025)), float(np.quantile(boot, 0.975))


def slice_table(scores, resamples=2000):
    err = scores["y_pred"] - scores["y_true"]
    groups = {
        "all": pd.Series("all", index=scores.index),
        "day": scores["day"],
        "pu_borough": scores["pu_borough"],
        "zone": scores["pu_location_id"].astype(str),
        "cbd": scores["cbd"].map({True: "CBD", False: "not CBD"}),
        "airport": scores["airport"].map({True: "airport", False: "not airport"}),
    }
    rows = []
    for slice_name, values in groups.items():
        for value, idx in scores.groupby(values).groups.items():
            e = err.loc[idx]
            if slice_name == "zone" and len(e) < 200:
                continue
            mae, low, high = bootstrap_mae(e, resamples)
            rows.append({"slice": slice_name, "value": value, "n": len(e), "mae": round(mae, 3), "mae_low": round(low, 3),
                         "mae_high": round(high, 3), "bias": round(float(e.mean()), 3)})
    return pd.DataFrame(rows)


def align(frames):
    """Rows that every version scored, in the same order."""
    unique = [f.drop_duplicates(KEY, keep=False) for f in frames]
    base = unique[0][KEY + ["y_true", "cbd"]]
    for original, f in zip(frames, unique):
        version = original["version"].iloc[0]
        base = base.merge(f[KEY + ["y_true", "cbd", "y_pred"]].rename(columns={"y_pred": version}),
                          on=KEY + ["y_true", "cbd"], how="inner", validate="one_to_one")
    return base


def version_table(frames, resamples=2000):
    aligned = align(frames)
    versions = [f["version"].iloc[0] for f in frames]
    rows = []
    for v in versions:
        for name, mask in (("all", slice(None)), ("CBD", aligned["cbd"])):
            mae, low, high = bootstrap_mae((aligned[v] - aligned["y_true"])[mask], resamples)
            rows.append({"comparison": v, "slice": name, "n": int(np.asarray(aligned.loc[mask, v]).size), "value": round(mae, 3),
                         "low": round(low, 3), "high": round(high, 3)})
    for a, b in itertools.combinations(versions, 2):
        for name, mask in (("all", slice(None)), ("CBD", aligned["cbd"])):
            diff, low, high = paired_diff((aligned[a] - aligned["y_true"])[mask], (aligned[b] - aligned["y_true"])[mask], resamples)
            verdict = f"{a} краща" if high < 0 else f"{b} краща" if low > 0 else "різниця в межах шуму"
            rows.append({"comparison": f"{a} - {b}", "slice": name, "n": int(np.asarray(aligned.loc[mask, a]).size),
                         "value": round(diff, 3), "low": round(low, 3), "high": round(high, 3), "verdict": verdict})
    return pd.DataFrame(rows)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("mode", choices=["slices", "versions"])
    p.add_argument("--scores", nargs="+", required=True)
    p.add_argument("--resamples", type=int, default=2000)
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    frames = [pd.read_parquet(s) for s in a.scores]
    if a.mode == "slices":
        table = slice_table(frames[0], a.resamples)
        path = out / f"slices_{Path(a.scores[0]).stem}.csv"
    else:
        table = version_table(frames, a.resamples)
        path = out / ("versions_" + "_".join(f["version"].iloc[0] for f in frames) + ".csv")
    table.to_csv(path, index=False)
    print(path)


if __name__ == "__main__":
    main()
