"""Run the real monitoring code on synthetic predictions and labels without AWS."""
import json
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DAY = "2025-01-05"
QUANTILES = ("q01", "q05", "q25", "q50", "q75", "q95", "q99")


def trip(pickup, duration, distance, fee):
    return {
        "lpep_pickup_datetime": pickup.isoformat(),
        "lpep_dropoff_datetime": (pickup + timedelta(minutes=duration)).isoformat(),
        "PULocationID": 161,
        "DOLocationID": 162,
        "trip_distance": distance,
        "cbd_congestion_fee": fee,
    }


def write_rows(path, rows):
    path.parent.mkdir()
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def main():
    day = datetime.fromisoformat(DAY)
    history = [trip(datetime(2024, 12, i), 12, distance, 0) for i, distance in enumerate((2, 3, 4), 1)]
    observed = [trip(day + timedelta(hours=i), duration, 3, 1 if i == 1 else 0)
                for i, duration in enumerate((8, 10, 12, 14), 1)]
    predictions = [
        {"trip_id": f"{row['lpep_pickup_datetime']}|161|162|{i}", "prediction": 12, "model_version": "practice", "source": "replay"}
        for i, row in enumerate(observed)
    ]
    stats = {
        "numeric": {
            "pair_median_distance": dict(zip(QUANTILES, (1, 2, 2.5, 3, 3.5, 4, 6))),
            "duration_min": dict(zip(QUANTILES, (3, 5, 8, 12, 15, 20, 30))),
        },
        "categorical": {"pu_borough": {"Manhattan": 1}},
    }
    with tempfile.TemporaryDirectory() as folder:
        scratch = Path(folder)
        write_rows(scratch / "trips" / "trips.jsonl", history + observed)
        write_rows(scratch / "log" / "predictions.jsonl", predictions)
        (scratch / "train_stats.json").write_text(json.dumps(stats), encoding="utf-8")
        (scratch / "zones.csv").write_text("LocationID,Borough\n161,Manhattan\n162,Manhattan\n", encoding="utf-8")
        subprocess.run(
            [
                sys.executable, str(ROOT / "monitor" / "monitor.py"),
                "--trips", str(scratch / "trips"), "--log", str(scratch / "log"),
                "--train-stats", str(scratch / "train_stats.json"), "--zones", str(scratch / "zones.csv"),
                "--cbd-zones", str(ROOT / "monitor" / "config" / "cbd_zones.json"),
                "--calibration", str(ROOT / "observe" / "calibration.csv"),
                "--day", DAY, "--out", str(ROOT / "evidence" / "local"),
            ],
            check=True,
        )
    print(f"evidence/local/day={DAY}/monitoring_report.csv (synthetic practice data)")


if __name__ == "__main__":
    main()
