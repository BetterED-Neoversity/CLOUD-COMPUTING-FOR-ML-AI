"""pipeline.definition() offline: the SDK v3 builds the JSON with every network call blocked.

Skipped when the SageMaker Python SDK is not installed (make setup of the course installs it).
The jobs of Topic 4 are replaced by stubs: only their file names and arguments matter here.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

try:
    import sagemaker.mlops.workflow  # noqa: F401
    HAVE_SDK = True
except ImportError:
    HAVE_SDK = False

DIGEST = "0" * 64
CONFIG = {
    "region": "us-east-1", "owner": "student", "name_prefix": "tlc", "pipeline_name": "tlc-eta-train",
    "pipeline_role_arn": "arn:aws:iam::111122223333:role/tlc-eta-pipeline",
    "job_role_arn": "arn:aws:iam::111122223333:role/tlc-sagemaker-job",
    "data_bucket": "tlc-data-student-12345", "models_bucket": "tlc-models-student-12345",
    "processing_image_uri": f"111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-prep@sha256:{DIGEST}",
    "model_package_group": "tlc-eta", "mae_threshold": 5.5, "hyperparameters": {"max_iter": 300},
}


def flatten(steps):
    for step in steps:
        yield step
        for branch in ("IfSteps", "ElseSteps"):
            yield from flatten(step.get("Arguments", {}).get(branch, []))


@unittest.skipUnless(HAVE_SDK, "sagemaker SDK v3 is not installed")
class Definition(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from eta_train.pipeline import build_pipeline
        from eta_train.session import make_session

        jobs = tempfile.mkdtemp()
        for name in ("features", "train", "evaluate"):
            Path(jobs, f"{name}.py").write_text("print('stub of Topic 4')\n")
        config = {**CONFIG, "jobs_dir": jobs}
        cls.definition = json.loads(build_pipeline(config, make_session(config, offline=True), code_version="abc123").definition())
        cls.steps = {s["Name"]: s for s in flatten(cls.definition["Steps"])}

    def test_the_dag_of_the_plan(self):
        self.assertEqual(list(self.steps), ["BuildTrainset", "IsNewTrainset", "Features", "Train", "Evaluate",
                                            "Gate", "Package", "Register", "GateFailed"])
        self.assertEqual(self.steps["Register"]["Type"], "RegisterModel")
        self.assertEqual(self.steps["GateFailed"]["Type"], "Fail")

    def test_the_candidate_is_packaged_before_it_is_registered(self):
        """The endpoint refuses pickle: Register gets the output of Package, not the model.joblib of Train."""
        package = self.steps["Package"]["Arguments"]
        self.assertEqual(package["AppSpecification"]["ContainerArguments"], ["--model-tar", "/opt/ml/processing/input/model/model.tar.gz",
                                                                              "--out", "/opt/ml/processing/output/package"])
        gate = self.steps["Gate"]["Arguments"]
        self.assertEqual([s["Name"] for s in gate["IfSteps"]], ["Package", "Register"])
        register = json.dumps(self.steps["Register"]["Arguments"])
        self.assertIn("Package", register, "the registered artifact is the output of Package")
        self.assertNotIn("Train", register.split("ModelDataUrl")[1][:300] if "ModelDataUrl" in register else "")
        self.assertIn("package_sha256", register)
        self.assertIn("PackageInfo", register)
        self.assertNotIn("CacheConfig", self.steps["Package"])

    def test_parameters_other_topics_pass(self):
        names = [p["Name"] for p in self.definition["Parameters"]]
        self.assertEqual(names, ["NewMonthManifest", "WindowMonths", "TrainFrom", "TestTo", "MaeThreshold", "TrainInstanceType", "RunTag"])

    def test_a_duplicate_ends_without_failure(self):
        guard = self.steps["IsNewTrainset"]["Arguments"]
        self.assertEqual(guard["ElseSteps"], [])
        self.assertEqual(guard["Conditions"][0]["LeftValue"]["Std:JsonGet"]["Path"], "is_new")

    def test_the_gate_reads_evaluation_json(self):
        paths = [c["LeftValue"]["Std:JsonGet"]["Path"] for c in self.steps["Gate"]["Arguments"]["Conditions"]]
        self.assertEqual(paths, ["verdict", "metrics.overall.mae_candidate"])

    def test_spot_checkpoints_and_retries(self):
        train = self.steps["Train"]
        self.assertTrue(train["Arguments"]["EnableManagedSpotTraining"])
        self.assertIn("MaxWaitTimeInSeconds", train["Arguments"]["StoppingCondition"])
        for name in ("BuildTrainset", "Features", "Train", "Evaluate", "Package"):
            types = sorted(t for policy in self.steps[name]["RetryPolicies"] for t in policy["ExceptionType"])
            self.assertEqual(types, ["SageMaker.CAPACITY_ERROR", "SageMaker.RESOURCE_LIMIT"], f"{name} must wait for the shared quota")

    def test_a_checkpoint_belongs_to_one_set_and_one_code_version(self):
        """A fixed prefix let the next training resume from the last one's final model and train nothing."""
        uri = self.steps["Train"]["Arguments"]["CheckpointConfig"]["S3Uri"]["Std:Join"]["Values"]
        self.assertTrue(uri[0].startswith("s3://tlc-models-student-12345/pipelines/eta-train/checkpoints/"))
        self.assertEqual(uri[1]["Std:JsonGet"]["Path"], "trainset_id")
        self.assertEqual(uri[3], "abc123")
        # Not the execution id and not RunTag: both would change the cache key of Train on every repeat.
        self.assertNotIn("Execution", json.dumps(uri))
        self.assertNotIn("RunTag", json.dumps(uri))

    def test_spot_0_builds_on_demand_training(self):
        """make upsert SPOT=0: on-demand Train without MaxWait (the API accepts it only with Spot)."""
        from eta_train.pipeline import build_pipeline
        from eta_train.session import make_session

        config = {**CONFIG, "jobs_dir": tempfile.mkdtemp(), "spot": False}
        for name in ("features", "train", "evaluate"):
            Path(config["jobs_dir"], f"{name}.py").write_text("print('stub of Topic 4')\n")
        definition = json.loads(build_pipeline(config, make_session(config, offline=True), code_version="abc123").definition())
        train = {s["Name"]: s for s in flatten(definition["Steps"])}["Train"]["Arguments"]
        self.assertFalse(train.get("EnableManagedSpotTraining", False))
        self.assertNotIn("MaxWaitTimeInSeconds", train["StoppingCondition"])
        self.assertEqual(train["StoppingCondition"]["MaxRuntimeInSeconds"], 1800)

    def test_cache_everywhere_but_the_guard(self):
        self.assertNotIn("CacheConfig", self.steps["BuildTrainset"])
        for name in ("Features", "Train", "Evaluate"):
            self.assertEqual(self.steps[name]["CacheConfig"], {"Enabled": True, "ExpireAfter": "P30D"})

    def test_features_read_the_set_by_its_id_not_by_execution(self):
        uri = self.steps["Features"]["Arguments"]["ProcessingInputs"][0]["S3Input"]["S3Uri"]
        self.assertEqual(json.dumps(uri).count("Execution."), 0, "an execution id in an input breaks the cache key")
        self.assertIn("training-sets/green/", json.dumps(uri))

    def test_features_do_not_drop_the_replay_week(self):
        """The third window of the lesson has 25-31 January as valid; the job of Topic 4 drops them unless told «none»."""
        container = self.steps["Features"]["Arguments"]["AppSpecification"]["ContainerArguments"]
        self.assertEqual(container[container.index("--holdout-from") + 1], "none")

    def test_features_follow_the_interface_of_topic_4(self):
        args = self.steps["Features"]["Arguments"]
        inputs = {i["InputName"]: i["S3Input"] for i in args["ProcessingInputs"]}
        self.assertEqual(inputs["validated"]["S3Uri"], "s3://tlc-data-student-12345/validated/green/")
        self.assertEqual(inputs["validated"]["LocalPath"], "/opt/ml/processing/input/validated")
        container = args["AppSpecification"]["ContainerArguments"]
        for flag in ("--trainset", "--validated-dir", "--zones", "--holdout-from", "--out"):
            self.assertIn(flag, container)
        evaluate = self.steps["Evaluate"]["Arguments"]["AppSpecification"]["ContainerArguments"]
        for flag in ("--model", "--test", "--trainset", "--out", "--billable-seconds"):
            self.assertIn(flag, evaluate)

    def test_no_argument_can_be_empty(self):
        """CreateProcessingJob refuses an empty string in ContainerArguments, so a parameter with an empty
        default never goes as a bare argument: it rides inside one "--name=value" string."""
        empty = {f"Parameters.{p['Name']}" for p in self.definition["Parameters"]
                 if p["Type"] == "String" and p.get("DefaultValue", "") == ""}
        for name, step in self.steps.items():
            container = step.get("Arguments", {}).get("AppSpecification", {}).get("ContainerArguments", [])
            bare = [a for a in container if isinstance(a, dict) and a.get("Get") in empty]
            self.assertEqual(bare, [], name)

    def test_jobs_carry_the_course_tags(self):
        for name, component in (("BuildTrainset", "prep"), ("Features", "prep"), ("Train", "train"), ("Evaluate", "eval")):
            tags = {t["Key"]: t["Value"] for t in self.steps[name]["Arguments"]["Tags"]}
            self.assertEqual(tags, {"course": "cloud-ml", "component": component, "owner": "student"}, name)

    def test_images_by_digest(self):
        image = self.steps["BuildTrainset"]["Arguments"]["AppSpecification"]["ImageUri"]
        self.assertTrue(image.endswith(f"@sha256:{DIGEST}"))

    def test_the_new_version_waits_for_a_human(self):
        register = self.steps["Register"]["Arguments"]
        self.assertEqual(register["ModelApprovalStatus"], "PendingManualApproval")
        self.assertEqual(register["ModelPackageGroupName"], "tlc-eta")
        self.assertIn("trainset_manifest", register["CustomerMetadataProperties"])
        self.assertEqual(register["CustomerMetadataProperties"]["code_version"], "abc123")
        self.assertEqual(register["CustomerMetadataProperties"]["hyperparameters"], "max_iter=300")


if __name__ == "__main__":
    unittest.main()
