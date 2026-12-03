"""The interface the pipeline of Topic 7 calls."""
import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pandas as pd

from conftest import require_feature

JOBS = Path(__file__).resolve().parent.parent / "jobs"


def trainset_from(processing_input, tmp_path):
    """A training-set manifest over the synthetic months, the validated files under their keys."""
    validated = tmp_path / "validated"
    roles = {"train": ("2024-10-01", "2024-11-30", ["2024-10", "2024-11"]),
             "valid": ("2024-12-01", "2024-12-31", ["2024-12"]),
             "test": ("2025-01-01", "2025-01-24", ["2025-01"])}
    out = {}
    for role, (start, end, months) in roles.items():
        items = []
        for month in months:
            year, mon = month.split("-")
            src = next(processing_input.rglob(f"year={year}/month={int(mon)}/part-0.parquet"))
            rel = f"year={year}/month={int(mon)}/green_tripdata_{month}.parquet"
            (validated / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, validated / rel)
            items.append({"month": month, "manifest_key": f"validated/manifests/green/{month}.json", "manifest_version_id": None,
                          "key": f"validated/green/{rel}", "version_id": "v", "sha256": "0" * 64, "rows": 1, "schema_version": "v1"})
        out[role] = {"from": start, "to": end, "months": items}
    manifest = {"schema_version": "1", "trainset_id": "0123456789abcdef", "dataset": "green", "new_month": "2025-01",
                "rule": {"window_months": 3, "train_from": None, "test_to": "2025-01-24"}, "roles": out, "created_by": "test"}
    path = tmp_path / "trainset" / "0123456789abcdef.json"
    path.parent.mkdir()
    path.write_text(json.dumps(manifest))
    return path, validated


def run_features(processing_input, tmp_path):
    trainset, validated = trainset_from(processing_input, tmp_path)
    out = tmp_path / "out"
    subprocess.run([sys.executable, str(JOBS / "features.py"), "--trainset", str(trainset), "--validated-dir", str(validated),
                    "--zones", str(processing_input / "zones" / "taxi_zone_lookup.csv"), "--out", str(out)], check=True)
    manifest = json.loads((out / "features_manifest.json").read_text())
    assert manifest["features_version"] == "0123456789abcdef"
    assert manifest["dataset_manifest"][0]["trainset_id"] == "0123456789abcdef"
    assert pd.read_parquet(out / "test")["pickup_datetime"].max() < pd.Timestamp("2025-01-25")
    return out


def test_features_take_the_trainset_of_the_pipeline(processing_input, tmp_path):
    run_features(processing_input, tmp_path)


def test_evaluate_takes_the_billable_seconds(processing_input, tmp_path):
    out = run_features(processing_input, tmp_path)
    require_feature(out, "pair_hour_median_speed")
    model_dir = tmp_path / "model"
    subprocess.run([sys.executable, str(JOBS / "train.py"), "--train-dir", str(out / "train"), "--valid-dir", str(out / "valid"),
                    "--model-dir", str(model_dir), "--checkpoint-dir", str(tmp_path / "ck"), "--max-iter", "20",
                    "--step-iterations", "20"], check=True, capture_output=True)
    with tarfile.open(tmp_path / "model.tar.gz", "w:gz") as tar:
        for f in model_dir.iterdir():
            tar.add(f, arcname=f.name)
    trainset = tmp_path / "trainset" / "0123456789abcdef.json"
    result = subprocess.run([sys.executable, str(JOBS / "evaluate.py"), "--model", str(tmp_path / "model.tar.gz"),
                             "--test", str(out / "test"), "--trainset", str(trainset), "--out", str(tmp_path / "eval"),
                             "--billable-seconds", "360", "--bootstrap-resamples", "1000"], capture_output=True, text=True)
    if "NotImplementedError" in result.stderr:  # the starter: decide() is the student's TODO(A)
        return
    assert result.returncode == 0, result.stderr
    evaluation = json.loads((tmp_path / "eval" / "evaluation.json").read_text())
    assert evaluation["cost_usd"]["training"] == round(360 / 3600 * 0.115, 6)
    assert evaluation["test_window"] == {"from": "2025-01-01", "to": "2025-01-24"}
    assert evaluation["trainset"]["trainset_id"] == "0123456789abcdef"
    assert evaluation["verdict"] in ("pass", "fail")
