"""Point in time: an aggregate feature of a month may only see trips from before that month."""
import json

import pandas as pd

from conftest import require_feature


def test_history_ends_before_each_target_month(features_dir):
    audit = json.loads((features_dir / "features_manifest.json").read_text())["point_in_time"]
    assert [a["month"] for a in audit] == ["2024-10", "2024-11", "2024-12", "2025-01"]
    # TODO(B): for every month with history, the latest source pickup is earlier than the earliest target pickup; October has no history
    raise NotImplementedError("TODO(B): write the point-in-time assertion")


def test_test_window_has_no_aggregate_from_its_own_month(features_dir):
    """Recompute the pair-hour median of one test row from December and earlier only."""
    require_feature(features_dir, "pair_hour_median_speed")
    test = pd.read_parquet(features_dir / "test")
    history = pd.concat([pd.read_parquet(features_dir / "train"), pd.read_parquet(features_dir / "valid")])
    row = test.dropna(subset=["pair_hour_median_speed"]).iloc[0]
    same = history[(history.pu_location_id == row.pu_location_id) & (history.do_location_id == row.do_location_id)
                   & (history.pickup_hour == row.pickup_hour)]
    expected = (same.trip_distance / (same.duration_min / 60)).median()
    assert abs(row.pair_hour_median_speed - expected) < 1e-9


def test_pair_distance_of_a_test_row_comes_from_the_past(features_dir):
    """The distance the model sees is the pair's median over December and earlier, not the trip's own meter."""
    test = pd.read_parquet(features_dir / "test")
    history = pd.concat([pd.read_parquet(features_dir / "train"), pd.read_parquet(features_dir / "valid")])
    row = test.dropna(subset=["pair_median_distance"]).iloc[0]
    same = history[(history.pu_location_id == row.pu_location_id) & (history.do_location_id == row.do_location_id)]
    assert abs(row.pair_median_distance - same.trip_distance.median()) < 1e-9
    assert row.pair_trips == len(same)
    october = pd.read_parquet(features_dir / "train").query("pickup_datetime < '2024-11-01'")
    assert october["pair_median_distance"].isna().all() and (october["pair_trips"] == 0).all()
