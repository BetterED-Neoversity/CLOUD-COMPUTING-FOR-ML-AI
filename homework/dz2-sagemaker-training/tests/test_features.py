"""Time split of the features job: no overlap, the holdout untouched, the statistics of the train sample."""
import json

import pandas as pd


def test_windows_do_not_overlap(features_dir):
    spans = {name: pd.read_parquet(features_dir / name)["pickup_datetime"] for name in ("train", "valid", "test")}
    assert spans["train"].max() < spans["valid"].min()
    assert spans["valid"].max() < spans["test"].min()
    assert spans["train"].min() >= pd.Timestamp("2024-10-01")


def test_replay_holdout_is_never_used(features_dir):
    """25-31 January 2025 belongs to the replay of Topic 6."""
    test = pd.read_parquet(features_dir / "test")
    assert test["pickup_datetime"].max() < pd.Timestamp("2025-01-25")


def test_train_stats_describe_the_train_window_only(features_dir):
    stats = json.loads((features_dir / "train_stats.json").read_text())
    train = pd.read_parquet(features_dir / "train")
    assert stats["window"] == {"from": "2024-10-01", "to": "2024-11-30"}
    assert stats["rows"] == len(train)
    assert {"pair_median_distance", "duration_min"} <= stats["numeric"].keys()
    assert abs(sum(stats["categorical"]["pu_borough"].values()) - 1) < 1e-6


def test_cbd_flag_only_in_schema_v2(features_dir):
    assert not pd.read_parquet(features_dir / "train")["is_cbd_trip"].any()
    assert pd.read_parquet(features_dir / "test")["is_cbd_trip"].any()


def test_train_stats_have_the_hour_for_topic_8(features_dir):
    shares = json.loads((features_dir / "train_stats.json").read_text())["categorical"]["pickup_hour"]
    assert set(shares) <= {str(h) for h in range(24)} and abs(sum(shares.values()) - 1) < 1e-4  # shares rounded to 6 digits


def test_baseline_speed_only_on_test_rows_and_from_the_past(features_dir):
    """The naive baseline of the evaluation job: pair, then hour, then overall median before the test window."""
    test = pd.read_parquet(features_dir / "test")
    assert test["baseline_speed_mph"].notna().all() and test["baseline_distance"].notna().all()
    train = pd.read_parquet(features_dir / "train")
    assert train["baseline_speed_mph"].isna().all() and train["baseline_distance"].isna().all()
    history = pd.concat([train, pd.read_parquet(features_dir / "valid")])
    row = test.iloc[0]
    pair = history[(history.pu_location_id == row.pu_location_id) & (history.do_location_id == row.do_location_id)]
    same = pair[pair.pickup_hour == row.pickup_hour]
    if len(same):
        assert abs(row.baseline_speed_mph - (same.trip_distance / (same.duration_min / 60)).median()) < 1e-9
    assert abs(row.baseline_distance - pair.trip_distance.median()) < 1e-9


def test_holdout_none_keeps_the_last_week_of_january(tmp_path):
    """The pipeline of Topic 7 runs after the replay: valid = January or 25-31 January must not come out empty."""
    import duckdb
    import features

    rows = [{"lpep_pickup_datetime": pd.Timestamp(day), "lpep_dropoff_datetime": pd.Timestamp(day) + pd.Timedelta(minutes=12),
             "PULocationID": 74, "DOLocationID": 75, "trip_distance": 2.0} for day in ("2025-01-20 08:00", "2025-01-27 08:00")]
    pd.DataFrame(rows).to_parquet(tmp_path / "jan.parquet")
    for holdout, expected in (("2025-01-25", 1), ("none", 2)):
        con = duckdb.connect()
        features.load_trips(con, [str(tmp_path / "jan.parquet")], holdout, "2025-01-31")
        assert con.execute("SELECT count(*) FROM trips").fetchone()[0] == expected, holdout


def test_curated_files_of_athena_have_no_extension(processing_input, tmp_path):
    """The CTAS of Athena writes Parquet files without .parquet: the job must still find them."""
    import shutil
    import features

    copy = tmp_path / "input"
    shutil.copytree(processing_input, copy)
    for f in (copy / "curated").rglob("*.parquet"):
        f.rename(f.with_name("20261026_162431_00007_reinm_" + f.stem))
    out = tmp_path / "out"
    features.main(["--input-dir", str(copy), "--output-dir", str(out), "--features-version", "f-athena"])
    assert (out / "features" / "features_manifest.json").exists() or any(out.rglob("features_manifest.json"))


def test_no_feature_is_known_only_after_the_trip():
    """The model predicts before the trip: the metered trip_distance is counted during it, so it is no feature."""
    import ast
    from pathlib import Path

    import train

    after_the_trip = {"trip_distance", "duration_min", "fare_amount", "total_amount", "lpep_dropoff_datetime"}
    ddp = ast.parse((Path(__file__).resolve().parent.parent / "ddp" / "train_ddp.py").read_text(encoding="utf-8"))
    ddp_inputs = [c for n in ddp.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) in ("NUMERIC", "FLAGS")
                  for c in ast.literal_eval(n.value)]
    assert len(ddp_inputs) >= 5
    assert not after_the_trip & set(train.FEATURES), train.FEATURES
    assert not after_the_trip & set(ddp_inputs), ddp_inputs
    assert {"pair_median_distance", "pair_trips"} <= set(train.FEATURES)
