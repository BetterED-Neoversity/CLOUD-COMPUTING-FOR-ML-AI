"""The window rule and the guard of build-trainset, on fake manifests: no AWS."""
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "steps"))
sys.path.insert(0, str(HERE))

import build_trainset as bt  # noqa: E402
from fakes import lake  # noqa: E402

ALL = ("2024-10", "2024-11", "2024-12", "2025-01", "2025-02")


def ranges(trainset):
    return {role: (r["from"], r["to"], [m["month"] for m in r["months"]]) for role, r in trainset["roles"].items()}


class Window(unittest.TestCase):
    def test_january_reproduces_the_split_of_topic_4(self):
        trainset = bt.build(lake(*ALL), "b", "validated/manifests/green/2025-01.json", 3, test_to="2025-01-24")
        self.assertEqual(ranges(trainset), {
            "train": ("2024-10-01", "2024-11-30", ["2024-10", "2024-11"]),
            "valid": ("2024-12-01", "2024-12-31", ["2024-12"]),
            "test": ("2025-01-01", "2025-01-24", ["2025-01"]),
        })

    def test_february_moves_the_window_by_a_month(self):
        trainset = bt.build(lake(*ALL), "b", "validated/manifests/green/2025-02.json", 3)
        self.assertEqual(ranges(trainset), {
            "train": ("2024-11-01", "2024-12-31", ["2024-11", "2024-12"]),
            "valid": ("2025-01-01", "2025-01-31", ["2025-01"]),
            "test": ("2025-02-01", "2025-02-28", ["2025-02"]),
        })

    def test_train_from_of_homework_4(self):
        trainset = bt.build(lake(*ALL), "b", "validated/manifests/green/2025-02.json", 3, train_from="2025-01-05")
        self.assertEqual(ranges(trainset), {
            "train": ("2025-01-05", "2025-01-24", ["2025-01"]),
            "valid": ("2025-01-25", "2025-01-31", ["2025-01"]),
            "test": ("2025-02-01", "2025-02-28", ["2025-02"]),
        })
        self.assertEqual(trainset["rule"]["valid_days"], 7)

    def test_a_missing_month_fails_with_its_key(self):
        with self.assertRaises(bt.WindowError) as caught:
            bt.build(lake("2024-10", "2024-12", "2025-01"), "b", "validated/manifests/green/2025-01.json", 3)
        self.assertIn("validated/manifests/green/2024-11.json", str(caught.exception))

    def test_a_key_that_is_not_a_monthly_manifest_fails(self):
        with self.assertRaises(bt.WindowError):
            bt.build(lake(*ALL), "b", "validated/manifests/green/2025-13-broken.json", 3)

    def test_test_to_outside_the_new_month_fails(self):
        with self.assertRaises(bt.WindowError):
            bt.window(date(2025, 1, 1), 3, test_to=date(2025, 2, 3))

    def test_train_from_too_late_fails(self):
        with self.assertRaises(bt.WindowError):
            bt.window(date(2025, 2, 1), 3, train_from=date(2025, 1, 28))

    def test_the_same_months_give_the_same_id(self):
        first = bt.build(lake(*ALL), "b", "validated/manifests/green/2025-01.json", 3, test_to="2025-01-24")
        second = bt.build(lake(*ALL), "b", "validated/manifests/green/2025-01.json", 3, test_to="2025-01-24")
        whole_month = bt.build(lake(*ALL), "b", "validated/manifests/green/2025-01.json", 3)
        self.assertEqual(first["trainset_id"], second["trainset_id"])
        self.assertNotEqual(first["trainset_id"], whole_month["trainset_id"])
        self.assertRegex(first["trainset_id"], r"^[0-9a-f]{16}$")

    def test_lineage_keeps_the_manifest_version_and_the_file_sha(self):
        trainset = bt.build(lake(*ALL), "b", "validated/manifests/green/2025-01.json", 3)
        month = trainset["roles"]["test"]["months"][0]
        self.assertEqual(month["manifest_key"], "validated/manifests/green/2025-01.json")
        self.assertTrue(month["manifest_version_id"])
        self.assertEqual(len(month["sha256"]), 64)
        self.assertEqual(month["schema_version"], "v2")


class Guard(unittest.TestCase):
    def run_step(self, s3, *extra):
        out = tempfile.mkdtemp()
        code = bt.main(["--bucket", "b", "--new-month-manifest", "validated/manifests/green/2025-02.json",
                        "--code-version", "abc123", "--execution-arn", "arn:test", "--out", out, *extra], s3=s3)
        manifest = json.loads((Path(out) / "trainset.json").read_text()) if code == 0 else None
        return code, manifest

    def test_first_execution_trains_a_duplicate_does_not(self):
        s3 = lake(*ALL)
        code, first = self.run_step(s3)
        self.assertEqual(code, 0)
        self.assertTrue(first["is_new"])
        code, duplicate = self.run_step(s3)
        self.assertEqual(code, 0, "a duplicate event is not a failure")
        self.assertFalse(duplicate["is_new"])
        self.assertEqual(first["trainset_id"], duplicate["trainset_id"])
        self.assertIn(f"training-sets/green/{first['trainset_id']}.json", s3.objects)

    def test_new_code_trains_the_same_set_again(self):
        s3 = lake(*ALL)
        self.run_step(s3)
        out = tempfile.mkdtemp()
        bt.main(["--bucket", "b", "--new-month-manifest", "validated/manifests/green/2025-02.json",
                 "--code-version", "def456", "--out", out], s3=s3)
        self.assertTrue(json.loads((Path(out) / "trainset.json").read_text())["is_new"])

    def test_a_run_tag_lets_a_deliberate_rerun_train(self):
        s3 = lake(*ALL)
        self.run_step(s3)
        code, rerun = self.run_step(s3, "--run-tag", "retry-1")
        self.assertEqual(code, 0)
        self.assertTrue(rerun["is_new"])
        self.assertTrue(rerun["marker_key"].endswith("-abc123-retry-1.json"))
        _, again = self.run_step(s3, "--run-tag", "retry-1")
        self.assertFalse(again["is_new"], "the same tag twice is a duplicate again")

    def test_empty_parameters_as_the_pipeline_passes_them(self):
        """The pipeline sends an unset TrainFrom, TestTo and RunTag as "--train-from=" and so on."""
        _, plain = self.run_step(lake(*ALL))
        code, joined = self.run_step(lake(*ALL), "--train-from=", "--test-to=", "--run-tag=")
        self.assertEqual(code, 0)
        self.assertEqual(joined["trainset_id"], plain["trainset_id"])
        self.assertEqual(joined["marker_key"], plain["marker_key"])

    def test_a_missing_month_ends_the_step_with_an_error(self):
        code, _ = self.run_step(lake("2024-12", "2025-01", "2025-02"))
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
