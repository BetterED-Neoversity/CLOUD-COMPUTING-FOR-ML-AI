"""Reading the metadata of a registered version: the form Topic 5 writes and the older JSON, no AWS."""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eta_train import registry  # noqa: E402


class Metadata(unittest.TestCase):
    def test_hyperparameters_as_key_value_pairs(self):
        self.assertEqual(registry.parse_hyperparameters("learning-rate=0.07 max-leaf-nodes=63"),
                         {"learning-rate": "0.07", "max-leaf-nodes": "63"})

    def test_an_older_json_string_is_read_too(self):
        self.assertEqual(registry.parse_hyperparameters('{"learning-rate":"0.07","max-leaf-nodes":63}'),
                         {"learning-rate": "0.07", "max-leaf-nodes": "63"})

    def test_empty_metadata_gives_no_hyperparameters(self):
        self.assertEqual(registry.parse_hyperparameters(""), {})
        self.assertEqual(registry.parse_hyperparameters(None), {})

    def test_a_value_may_contain_an_equals_sign(self):
        self.assertEqual(registry.parse_hyperparameters("objective=reg:squarederror eval=a=b"),
                         {"objective": "reg:squarederror", "eval": "a=b"})

    def test_manifest_keys_in_both_forms(self):
        self.assertEqual(registry.manifest_keys("curated/manifests/green/a.json"), ["curated/manifests/green/a.json"])
        self.assertEqual(registry.manifest_keys("curated/manifests/green/a.json curated/manifests/green/b.json"),
                         ["curated/manifests/green/a.json", "curated/manifests/green/b.json"])
        self.assertEqual(registry.manifest_keys('["a.json", "b.json"]'), ["a.json", "b.json"])
        self.assertEqual(registry.manifest_keys(""), [])


class ServedBaseline(unittest.TestCase):
    def test_uses_the_served_version_without_listing_newer_packages(self):
        sm = Mock()
        arn = "arn:aws:sagemaker:us-east-1:111122223333:model-package/tlc-eta/5"
        sm.describe_endpoint.return_value = {"EndpointStatus": "InService", "EndpointConfigName": "live"}
        sm.describe_endpoint_config.return_value = {
            "ProductionVariants": [{"ModelName": "live", "ServerlessConfig": {"MaxConcurrency": 1}}]
        }
        sm.describe_model.return_value = {"PrimaryContainer": {"ModelPackageName": arn}}
        sm.describe_model_package.return_value = {"ModelApprovalStatus": "Approved", "ModelPackageArn": arn}
        self.assertEqual(registry.served_approved(sm, "tlc-eta", "tlc-eta")["ModelPackageArn"], arn)
        sm.list_model_packages.assert_not_called()

    def test_cannot_read_baseline_mid_deployment(self):
        sm = Mock()
        sm.describe_endpoint.return_value = {"EndpointStatus": "Updating"}
        with self.assertRaisesRegex(SystemExit, "InService"):
            registry.served_approved(sm, "tlc-eta", "tlc-eta")
        sm.describe_model_package.assert_not_called()


class Reproduction(unittest.TestCase):
    def compare(self, baseline_window, new_window, baseline_rows=33956, new_rows=33956):
        sm = Mock()
        packages = []
        for manifest, suffix in (("reference", "base"), ("new", "new")):
            packages.append({
                "CustomerMetadataProperties": {"trainset_manifest": f"s3://data/{manifest}"},
                "ModelMetrics": {"ModelQuality": {"Statistics": {"S3Uri": f"s3://data/eval-{suffix}"}}},
            })
        sm.describe_model_package.side_effect = packages
        manifests = {"roles": {"test": {"months": [{"month": "2025-01", "sha256": "same"}]}}}
        reports = {
            "s3://data/reference": manifests,
            "s3://data/new": manifests,
            "s3://data/eval-base": {"test_window": baseline_window, "metrics": {"overall": {"mae_candidate": 3.5873, "n": baseline_rows}}},
            "s3://data/eval-new": {"test_window": new_window, "metrics": {"overall": {"mae_candidate": 3.59, "n": new_rows}}},
        }
        with patch.object(registry, "read_json", side_effect=lambda client, uri: reports[uri]):
            return registry.compare_with_v1(sm, None, {"v1_package_arn": "base", "data_bucket": "data"}, "new")

    def test_matching_inputs(self):
        january = {"from": "2025-01-01", "to": "2025-01-24"}
        report = self.compare(january, january)
        for check in ("same_months", "same_test_window", "same_test_rows", "mae_within_tolerance"):
            self.assertTrue(report[check], check)

    def test_equal_months_do_not_prove_equal_test_windows(self):
        january = {"from": "2025-01-01", "to": "2025-01-24"}
        report = self.compare(january, {**january, "to": "2025-01-31"}, new_rows=35000)
        self.assertTrue(report["same_months"])
        self.assertFalse(report["same_test_window"])
        self.assertFalse(report["same_test_rows"])

    def test_missing_evaluation_metadata_does_not_count_as_a_match(self):
        report = self.compare(None, None, baseline_rows=None, new_rows=None)
        self.assertFalse(report["same_test_window"])
        self.assertFalse(report["same_test_rows"])


class StartWhenTheAccountIsBusy(unittest.TestCase):
    def test_waits_while_the_shared_quota_is_taken(self):
        from botocore.exceptions import ClientError

        from eta_train.__main__ import start

        calls, waits = [], []

        class Sagemaker:
            def start_pipeline_execution(self, **request):
                calls.append(request)
                if len(calls) < 3:
                    raise ClientError({"Error": {"Code": "ResourceLimitExceeded", "Message": "busy"}}, "StartPipelineExecution")
                return {"PipelineExecutionArn": "arn:execution"}

        self.assertEqual(start(Sagemaker(), sleep=waits.append, PipelineName="p")["PipelineExecutionArn"], "arn:execution")
        self.assertEqual(waits, [60, 60])

    def test_other_errors_are_not_retried(self):
        from botocore.exceptions import ClientError

        from eta_train.__main__ import start

        class Sagemaker:
            def start_pipeline_execution(self, **request):
                raise ClientError({"Error": {"Code": "ValidationException", "Message": "bad"}}, "StartPipelineExecution")

        with self.assertRaises(ClientError):
            start(Sagemaker(), sleep=lambda s: self.fail("no wait on a validation error"), PipelineName="p")


if __name__ == "__main__":
    unittest.main()
