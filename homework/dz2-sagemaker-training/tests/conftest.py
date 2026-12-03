"""Synthetic Topic 3 output for the tests: no AWS, no download, a few thousand rows."""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

TOPIC = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOPIC / "jobs"))
sys.path.insert(0, str(TOPIC / "tlc-prep" / "src"))  # tests/test_rules.py: tlc_prep of this folder

ZONES = pd.DataFrame({
    "LocationID": [1, 43, 74, 75, 132, 138, 236, 237],
    "Borough": ["EWR", "Manhattan", "Manhattan", "Manhattan", "Queens", "Queens", "Manhattan", "Manhattan"],
    "Zone": ["Newark Airport", "Central Park", "East Harlem North", "East Harlem South", "JFK Airport",
             "LaGuardia Airport", "Upper East Side North", "Upper East Side South"],
    "service_zone": ["EWR", "Yellow Zone", "Boro Zone", "Boro Zone", "Airports", "Airports", "Yellow Zone", "Yellow Zone"],
})


def month_frame(rng, month, rows, with_cbd):
    start = pd.Timestamp(f"{month}-01")
    end = start + pd.offsets.MonthBegin(1)
    seconds = rng.integers(0, int((end - start).total_seconds()), rows)
    pickup = start + pd.to_timedelta(seconds, unit="s")
    distance = rng.uniform(0.5, 12, rows).round(2)
    speed = rng.uniform(6, 25, rows)
    duration = pd.to_timedelta((distance / speed * 3600).astype(int), unit="s")
    frame = pd.DataFrame({
        "lpep_pickup_datetime": pickup.astype("datetime64[us]"),
        "lpep_dropoff_datetime": (pickup + duration).astype("datetime64[us]"),
        "PULocationID": rng.choice(ZONES["LocationID"], rows).astype("int32"),
        "DOLocationID": rng.choice(ZONES["LocationID"], rows).astype("int32"),
        "trip_distance": distance,
        "fare_amount": (distance * 3).round(2),
    })
    if with_cbd:
        frame["cbd_congestion_fee"] = np.where(rng.random(rows) < 0.1, 0.75, 0.0)
    return frame


@pytest.fixture(scope="session")
def processing_input(tmp_path_factory):
    """<tmp>/input with manifests/, curated/<version>/year=/month=/ and zones/, as the job sees them."""
    root = tmp_path_factory.mktemp("processing") / "input"
    rng = np.random.default_rng(7)
    versions = {"green-2024q4-test": ["2024-10", "2024-11", "2024-12"], "green-2025-01-v2-test": ["2025-01"]}
    for version, months in versions.items():
        entries = []
        for month in months:
            year, mon = month.split("-")
            folder = root / "curated" / version / f"year={year}" / f"month={int(mon)}"
            folder.mkdir(parents=True)
            frame = month_frame(rng, month, 1500, with_cbd=month >= "2025-01")
            frame.to_parquet(folder / "part-0.parquet", index=False)
            entries.append({"month": month, "key": f"validated/green/{month}.parquet", "version_id": "v", "sha256": "0" * 64,
                            "rows": len(frame), "schema_version": "v2" if month >= "2025-01" else "v1", "rules_commit": "test",
                            "manifest_key": f"validated/manifests/green/{month}.json", "manifest_version_id": None})
        (root / "manifests" / version).mkdir(parents=True)
        (root / "manifests" / version / f"{version}.json").write_text(json.dumps({
            "dataset_version": version, "months": entries, "curated_prefix": f"curated/{version}/",
            "ctas_query_id": "test", "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}))
    (root / "zones").mkdir()
    ZONES.to_csv(root / "zones" / "taxi_zone_lookup.csv", index=False)
    return root


@pytest.fixture(scope="session")
def features_dir(processing_input, tmp_path_factory):
    import features
    out = tmp_path_factory.mktemp("features")
    features.main(["--input-dir", str(processing_input), "--output-dir", str(out), "--features-version", "f-test"])
    return out


def require_feature(frame_dir, column):
    """Stop with the name of the TODO when the features job does not compute `column` yet."""
    frame = pd.read_parquet(frame_dir / "train")
    if column not in frame or frame[column].isna().all():
        raise NotImplementedError(f"TODO(B): jobs/features.py does not compute {column} yet, so this test has nothing to check")


def pytest_terminal_summary(terminalreporter):
    """Tell the expected failures of the starter (a TODO to write) from the real ones."""
    failed = terminalreporter.stats.get("failed", [])
    todo = [r for r in failed if "TODO(" in r.longreprtext]
    other = [r for r in failed if r not in todo]
    if not failed:
        return
    terminalreporter.section("expected failures of the starter: a TODO is still open")
    for r in todo:
        lines = [l for l in r.longreprtext.splitlines() if "TODO(" in l]
        line = next((l for l in lines if l.startswith("E")), lines[0])
        terminalreporter.write_line(f"{r.nodeid}\n    {line.lstrip('E >').strip()}")
    terminalreporter.write_line(f"{len(todo)} expected (TODO), {len(other)} unexpected")
    if other:
        terminalreporter.write_line("unexpected: " + ", ".join(r.nodeid for r in other), red=True)
