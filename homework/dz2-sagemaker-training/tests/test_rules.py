"""Tests of the row rules and the validator on small synthetic files: no AWS, no network.

    make test

Each test writes a tiny Parquet file with the columns of the contract green v1,
runs tlc_prep.validator on it and checks which rows went where.
"""
import json
import tempfile
import unittest
from pathlib import Path

import duckdb

from tlc_prep import rules, validator

CONTRACT = validator.load_contract("green", "v1")


def write_month(path, rows, extra_columns=""):
    """rows: (pickup, dropoff, distance, fare) for December 2024; other columns get valid values."""
    values = ", ".join(
        f"(TIMESTAMP '{p}', TIMESTAMP '{d}', {dist}, {fare})" for p, d, dist, fare in rows
    )
    duckdb.connect().execute(
        f"""
        COPY (
            SELECT 2::INTEGER AS VendorID, p AS lpep_pickup_datetime, d AS lpep_dropoff_datetime,
                   'N' AS store_and_fwd_flag, 1::BIGINT AS RatecodeID, 74::INTEGER AS PULocationID,
                   75::INTEGER AS DOLocationID, 1::BIGINT AS passenger_count, dist::DOUBLE AS trip_distance,
                   fare::DOUBLE AS fare_amount, 0.0::DOUBLE AS extra, 0.5::DOUBLE AS mta_tax, 0.0::DOUBLE AS tip_amount,
                   0.0::DOUBLE AS tolls_amount, NULL::DOUBLE AS ehail_fee, 1.0::DOUBLE AS improvement_surcharge,
                   (fare + 1.5)::DOUBLE AS total_amount, 1::BIGINT AS payment_type, 1::BIGINT AS trip_type,
                   0.0::DOUBLE AS congestion_surcharge {extra_columns}
            FROM (VALUES {values}) AS t(p, d, dist, fare)
        ) TO '{path}' (FORMAT parquet)
        """
    )


GOOD = ("2024-12-05 10:00:00", "2024-12-05 10:20:00", 3.1, 15.0)


class Rules(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def violations(self, rows, max_bad_share=1.0):
        path = self.dir / "green_tripdata_2024-12.parquet"
        write_month(path, rows)
        return validator.validate_file(path, 2024, 12, CONTRACT, max_bad_share=max_bad_share, workdir=self.dir)

    def test_a_good_row_passes_every_rule(self):
        result = self.violations([GOOD])
        self.assertEqual(result["rows"], 1)
        self.assertEqual(set(result["violations"].values()), {0})

    def test_pickup_outside_the_month_of_the_file(self):
        result = self.violations([GOOD, ("2008-12-31 23:08:01", "2008-12-31 23:30:00", 2.0, 10.0)])
        self.assertEqual(result["violations"]["pickup_in_file_month"], 1)

    def test_the_first_second_of_the_next_month_is_outside(self):
        result = self.violations([GOOD, ("2025-01-01 00:00:00", "2025-01-01 00:10:00", 2.0, 10.0)])
        self.assertEqual(result["violations"]["pickup_in_file_month"], 1)

    def test_negative_fare(self):
        result = self.violations([GOOD, ("2024-12-05 11:00:00", "2024-12-05 11:10:00", 1.0, -5.0)])
        self.assertEqual(result["violations"]["non_negative_amounts"], 1)

    # TODO: tests of your rules positive_distance and plausible_duration: a zero distance, a negative or zero duration, a trip longer than 3 hours

    def test_broken_rows_go_to_quarantine_with_reasons(self):
        result = self.violations([GOOD, ("2008-12-31 23:08:01", "2008-12-31 23:30:00", 2.0, -1.0)])
        self.assertEqual(result["rows_quarantined"], 1)
        reasons = duckdb.connect().execute(f"SELECT _violations FROM '{result['bad_path']}'").fetchone()[0]
        self.assertIn("pickup_in_file_month", reasons)
        self.assertIn("non_negative_amounts", reasons)

    def test_too_many_broken_rows_reject_the_file(self):
        bad = ("2008-12-31 23:08:01", "2008-12-31 23:30:00", 2.0, 10.0)
        with self.assertRaises(validator.ContractViolation):
            self.violations([GOOD, bad, bad], max_bad_share=rules.MAX_BAD_SHARE)


class Contract(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_a_new_column_sends_the_whole_file_to_quarantine(self):
        raw = self.dir / "bucket"
        source = self.dir / "green_tripdata_2025-01.parquet"
        write_month(source, [("2025-01-05 10:00:00", "2025-01-05 10:20:00", 3.1, 15.0)], ", 0.75 AS cbd_congestion_fee")
        store = validator.LocalStore(raw)
        (raw / "raw").mkdir(parents=True)
        (raw / "raw" / source.name).write_bytes(source.read_bytes())
        result = validator.process_object(store, f"raw/{source.name}")
        self.assertEqual(result["decision"], "quarantined")
        self.assertIn("cbd_congestion_fee", result["reason"])
        reason = json.loads((raw / result["reason_key"]).read_text())
        self.assertEqual(reason["schema_version"], "v1")

    def test_a_second_delivery_changes_nothing(self):
        raw = self.dir / "bucket"
        source = self.dir / "green_tripdata_2024-12.parquet"
        write_month(source, [GOOD])
        store = validator.LocalStore(raw)
        (raw / "raw").mkdir(parents=True)
        (raw / "raw" / source.name).write_bytes(source.read_bytes())
        first = validator.process_object(store, f"raw/{source.name}")
        second = validator.process_object(store, f"raw/{source.name}")
        self.assertEqual((first["decision"], second["decision"]), ("validated", "duplicate"))


if __name__ == "__main__":
    unittest.main()
