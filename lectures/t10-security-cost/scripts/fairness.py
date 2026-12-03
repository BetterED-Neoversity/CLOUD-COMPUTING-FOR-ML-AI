"""Quality of the ETA model by slice, with bootstrap intervals: what fairlearn's MetricFrame
gives for MAE, computed with pandas so that the course repository needs no scikit-learn.

    from fairness import slice_report
    slice_report(predictions, "pu_borough")
"""
import numpy as np
import pandas as pd

LATE_MINUTES = 10


def metrics(y_true, y_pred):
    error = np.abs(np.asarray(y_pred) - np.asarray(y_true))
    return {"mae": float(error.mean()), "share_err_gt_10": float((error > LATE_MINUTES).mean())}


def bootstrap(y_true, y_pred, resamples=1000, level=0.95, seed=0):
    """Percentile intervals of MAE and of the share of errors > 10 min."""
    rng = np.random.default_rng(seed)
    error = np.abs(np.asarray(y_pred) - np.asarray(y_true))
    idx = rng.integers(0, len(error), size=(resamples, len(error)))
    sample = error[idx]
    low, high = (1 - level) / 2 * 100, (1 + level) / 2 * 100
    mae, late = sample.mean(axis=1), (sample > LATE_MINUTES).mean(axis=1)
    return {"mae_low": float(np.percentile(mae, low)), "mae_high": float(np.percentile(mae, high)),
            "late_low": float(np.percentile(late, low)), "late_high": float(np.percentile(late, high))}


def slice_report(df, column, pred="y_pred", min_rows=100, resamples=1000, seed=0):
    """One row per value of `column`: n, MAE with its interval, share of errors > 10 min with
    its interval, the gap to the best large group, and whether the group is large enough to judge."""
    # A fixed row order makes the bootstrap reproducible whatever order the file came in.
    order = ["trip_id"] if "trip_id" in df.columns else ["y_true", pred]
    df = df.sort_values(order, kind="mergesort").reset_index(drop=True)
    rows = []
    for value, group in df.groupby(column, dropna=False):
        row = {"slice": column, "value": str(value), "n": len(group), **metrics(group["y_true"], group[pred])}
        row.update(bootstrap(group["y_true"], group[pred], resamples=resamples, seed=seed))
        row["enough_rows"] = len(group) >= min_rows
        rows.append(row)
    report = pd.DataFrame(rows).sort_values("n", ascending=False).reset_index(drop=True)
    best = report.loc[report["enough_rows"], "mae"].min()
    report["mae_gap_to_best"] = report["mae"] - best
    return report
