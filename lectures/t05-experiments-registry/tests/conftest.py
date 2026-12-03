"""A small real model for the tests: Topic 4's train.py on synthetic features, no AWS, no download."""
import sys
import tarfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

TOPIC = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOPIC))
from steps.common import T04  # noqa: E402

sys.path.insert(0, str(T04 / "jobs"))
sys.path.insert(0, str(TOPIC / "image"))
BOROUGHS = ["Bronx", "Brooklyn", "Manhattan", "Queens"]


@pytest.fixture(autouse=True)
def work_in_tmp(tmp_path, monkeypatch):
    """MLflow and the SDK write folders into the current directory (mlruns/): keep them out of the repo."""
    monkeypatch.chdir(tmp_path)


def features_frame(rng, rows):
    distance = rng.uniform(0.3, 15, rows).round(2)
    hour = rng.integers(0, 24, rows)
    speed = np.where((hour >= 7) & (hour <= 9), 8.0, 14.0) * rng.uniform(0.8, 1.2, rows)
    return pd.DataFrame({
        "pu_location_id": rng.integers(1, 265, rows), "do_location_id": rng.integers(1, 265, rows),
        "pickup_hour": hour, "day_of_week": rng.integers(0, 7, rows), "is_weekend": rng.integers(0, 2, rows),
        "is_rush_hour": ((hour >= 7) & (hour <= 9)).astype(int), "is_airport_trip": (distance > 12).astype(int),
        "pair_median_distance": distance, "pair_trips": rng.integers(0, 500, rows),
        "pair_hour_median_speed": np.where(rng.random(rows) < 0.3, np.nan, speed),
        "pair_hour_trips": rng.integers(1, 80, rows).astype(float),
        "pu_borough": rng.choice(BOROUGHS, rows), "do_borough": rng.choice(BOROUGHS, rows),
        "duration_min": distance / speed * 60,
    })


@pytest.fixture(scope="session")
def training_tar(tmp_path_factory):
    """model.tar.gz exactly as a training job of homework 2 writes it (model.joblib + metadata.json)."""
    import train
    root = tmp_path_factory.mktemp("job")
    rng = np.random.default_rng(5)
    for split, rows in (("train", 3000), ("valid", 800)):
        (root / split).mkdir()
        features_frame(rng, rows).to_parquet(root / split / "part-0.parquet", index=False)
    model_dir = root / "model"
    train.main(["--train-dir", str(root / "train"), "--valid-dir", str(root / "valid"), "--model-dir", str(model_dir),
                "--checkpoint-dir", str(root / "checkpoints"), "--max-iter", "20", "--step-iterations", "10"])
    target = root / "model.tar.gz"
    with tarfile.open(target, "w:gz") as tar:
        for f in ("model.joblib", "metadata.json"):
            tar.add(model_dir / f, arcname=f)
    return target


@pytest.fixture(scope="session")
def package(training_tar, tmp_path_factory):
    from steps.package import build_package
    out = tmp_path_factory.mktemp("package")
    meta = build_package(training_tar, out, {"training_job_name": "tlc-trial-test-001"})
    return {"dir": out / "package", "tar": out / "model.tar.gz", "meta": meta}
