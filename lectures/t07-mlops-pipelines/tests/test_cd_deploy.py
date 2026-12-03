"""The CD function on fake SageMaker, runtime and Parameter Store clients: no AWS."""
import io
import json
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# tlc_prep from the library of Topic 2 (naming.py, cd_deploy.py): the student folder sits next to
# t02-iac-containers, the solution folder of the author three levels deeper in the workspace.
for candidate in (HERE.parents[1] / "t02-iac-containers" / "tlc-prep" / "src",
                  HERE.parents[3] / "students" / "t02-iac-containers" / "tlc-prep" / "src"):
    if candidate.exists():
        sys.path.insert(0, str(candidate))
        break

import tlc_prep  # noqa: E402

# In the solution folder cd_deploy.py sits next to the tests; in the library it is a module of tlc_prep.
tlc_prep.__path__.append(str(HERE.parent / "tlc_prep"))
from tlc_prep import cd_deploy  # noqa: E402

EVENT = json.loads((HERE.parent / "events" / "model-package-approved.json").read_text())
V2 = "arn:aws:sagemaker:us-east-1:111122223333:model-package/tlc-eta/2"
V3 = EVENT["detail"]["ModelPackageArn"]
ENV = {
    "ENDPOINT_NAME": "tlc-eta", "VARIANT_NAME": "AllTraffic", "MODEL_PACKAGE_GROUP": "tlc-eta",
    "MODEL_ROLE_ARN": "arn:aws:iam::111122223333:role/tlc-sagemaker-job",
    "PARAM_PREVIOUS": "/tlc/eta/previous-model-package-arn", "PARAM_CURRENT": "/tlc/eta/current-model-package-arn",
    "SMOKE_PAYLOAD": '{"pair_median_distance": 2.1}', "WAIT_DELAY_S": "1", "WAIT_ATTEMPTS": "1",
}


class FakeSageMaker:
    def __init__(self, status="InService", served=V2):
        self.status = status
        self.configs = {"tlc-eta-config-1": {"EndpointConfigName": "tlc-eta-config-1", "ProductionVariants": [
            {"VariantName": "AllTraffic", "ModelName": "tlc-eta-model-1",
             "ServerlessConfig": {"MemorySizeInMB": 2048, "MaxConcurrency": 2}}]}}
        self.models = {"tlc-eta-model-1": {"PrimaryContainer": {"ModelPackageName": served}}}
        self.endpoint_config = "tlc-eta-config-1"
        self.calls = []
        # What the registered container of Topic 5 carries; the CD must keep it next to the ARN.
        self.package_environment = {"SAGEMAKER_PROGRAM": "eta_inference.py", "ETA_MODEL_FORMAT": "skops"}

    def describe_model_package(self, ModelPackageName):
        return {"ModelPackageArn": ModelPackageName,
                "InferenceSpecification": {"Containers": [{"Image": "111122223333.dkr.ecr.us-east-1.amazonaws.com/tlc-eta@sha256:" + "0" * 64,
                                                           "Environment": dict(self.package_environment)}]}}

    def describe_endpoint(self, EndpointName):
        return {"EndpointName": EndpointName, "EndpointStatus": self.status, "EndpointConfigName": self.endpoint_config}

    def describe_endpoint_config(self, EndpointConfigName):
        return self.configs[EndpointConfigName]

    def describe_model(self, ModelName):
        return self.models[ModelName]

    def create_model(self, ModelName, ExecutionRoleArn, PrimaryContainer, Tags):
        self.calls.append(("create_model", ModelName, Tags))
        self.models[ModelName] = {"PrimaryContainer": PrimaryContainer}

    def create_endpoint_config(self, EndpointConfigName, ProductionVariants, Tags):
        self.calls.append(("create_endpoint_config", EndpointConfigName, ProductionVariants))
        self.configs[EndpointConfigName] = {"EndpointConfigName": EndpointConfigName, "ProductionVariants": ProductionVariants}

    def update_endpoint(self, EndpointName, EndpointConfigName):
        self.calls.append(("update_endpoint", EndpointConfigName))
        self.endpoint_config = EndpointConfigName

    def get_waiter(self, name):
        assert name == "endpoint_in_service"
        sm = self

        class Waiter:
            def wait(self, **kwargs):
                sm.calls.append(("wait",))
        return Waiter()


def pytest_free_botocore():
    """A botocore session, or None when botocore is not installed (the Lambda image has it, a bare venv may not)."""
    try:
        import botocore.session
    except ImportError:
        return None
    return botocore.session.get_session()


class FakeRuntime:
    def __init__(self, body=b'{"predicted_duration_sec": 612.0}'):
        self.body = body

    def invoke_endpoint(self, **kwargs):
        return {"Body": io.BytesIO(self.body)}


class FakeSSM:
    def __init__(self):
        self.values = {ENV["PARAM_PREVIOUS"]: "none", ENV["PARAM_CURRENT"]: "none"}

    def get_parameter(self, Name):
        return {"Parameter": {"Value": self.values[Name]}}

    def put_parameter(self, Name, Value, Type, Overwrite):
        self.values[Name] = Value


class CdDeploy(unittest.TestCase):
    def setUp(self):
        os.environ["TLC_OWNER"] = "student"
        os.environ["TLC_NAME_PREFIX"] = "tlc"

    def deployer(self, sm=None, runtime=None, ssm=None):
        self.sm, self.ssm = sm or FakeSageMaker(), ssm or FakeSSM()
        return cd_deploy.Deployer(self.sm, runtime or FakeRuntime(), self.ssm, env=ENV)

    def test_approved_version_is_deployed_and_remembered(self):
        result = self.deployer().on_event(EVENT)
        self.assertEqual(result["status"], "deployed")
        self.assertEqual(self.ssm.values[ENV["PARAM_PREVIOUS"]], V2)
        self.assertEqual(self.ssm.values[ENV["PARAM_CURRENT"]], V3)
        names = [c[0] for c in self.sm.calls]
        self.assertEqual(names, ["create_model", "create_endpoint_config", "update_endpoint", "wait"])

    def test_the_variant_name_and_the_serverless_config_stay(self):
        self.deployer().on_event(EVENT)
        variants = next(c[2] for c in self.sm.calls if c[0] == "create_endpoint_config")
        self.assertEqual(variants[0]["VariantName"], "AllTraffic")
        self.assertEqual(variants[0]["ServerlessConfig"], {"MemorySizeInMB": 2048, "MaxConcurrency": 2})

    def test_model_and_config_carry_the_course_tags(self):
        self.deployer().on_event(EVENT)
        tags = next(c[2] for c in self.sm.calls if c[0] == "create_model")
        self.assertIn({"Key": "component", "Value": "serve"}, tags)
        self.assertTrue(next(c[1] for c in self.sm.calls if c[0] == "create_model").startswith("tlc-eta-v3-"))

    def created_container(self):
        return next(v for k, v in self.sm.models.items() if k.startswith("tlc-eta-v"))["PrimaryContainer"]

    def test_the_container_gets_its_package_environment_and_the_arn(self):
        self.deployer().on_event(EVENT)
        self.assertEqual(self.created_container(), {
            "ModelPackageName": V3,
            "Environment": {"SAGEMAKER_PROGRAM": "eta_inference.py", "ETA_MODEL_FORMAT": "skops", "TLC_MODEL_PACKAGE_ARN": V3}})

    def test_the_arn_of_the_package_wins_over_one_inside_the_package(self):
        sm = FakeSageMaker()
        sm.package_environment["TLC_MODEL_PACKAGE_ARN"] = "arn:old"
        self.deployer(sm=sm).on_event(EVENT)
        self.assertEqual(self.created_container()["Environment"]["TLC_MODEL_PACKAGE_ARN"], V3)

    def test_a_package_without_an_environment_still_gets_the_arn(self):
        sm = FakeSageMaker()
        sm.package_environment = {}
        self.deployer(sm=sm).on_event(EVENT)
        self.assertEqual(self.created_container()["Environment"], {"TLC_MODEL_PACKAGE_ARN": V3})

    def test_a_rollback_sets_the_arn_of_the_version_it_returns_to(self):
        ssm = FakeSSM()
        ssm.values[ENV["PARAM_PREVIOUS"]] = V2
        self.deployer(sm=FakeSageMaker(served=V3), ssm=ssm).rollback()
        self.assertEqual(self.created_container()["Environment"]["TLC_MODEL_PACKAGE_ARN"], V2)

    def test_the_create_model_request_fits_the_botocore_model(self):
        """Structure, lengths and patterns of the SageMaker API model; the real answer of the service came in the course-account run (the model the CD function created)."""
        botocore_session = pytest_free_botocore()
        if botocore_session is None:
            self.skipTest("botocore is not installed")
        import re
        from botocore.validate import validate_parameters
        self.deployer().on_event(EVENT)
        container = self.created_container()
        client = botocore_session.create_client("sagemaker", region_name="us-east-1",
                                                aws_access_key_id="x", aws_secret_access_key="x")
        model = client.meta.service_model
        validate_parameters({"ModelName": "tlc-eta-v3", "ExecutionRoleArn": ENV["MODEL_ROLE_ARN"], "PrimaryContainer": container},
                            model.operation_model("CreateModel").input_shape)
        shape = model.shape_for("ContainerDefinition").members
        env_shape = shape["Environment"]
        self.assertLessEqual(len(container["Environment"]), env_shape.metadata["max"])
        for key, value in container["Environment"].items():
            for text, part in ((key, env_shape.key), (value, env_shape.value)):
                self.assertLessEqual(len(text), part.metadata["max"], text)
                self.assertRegex(text, "^(?:" + part.metadata["pattern"] + ")$")
        self.assertTrue(re.fullmatch(shape["ModelPackageName"].metadata["pattern"], container["ModelPackageName"]))

    def test_a_second_event_for_the_same_version_is_skipped(self):
        result = self.deployer(sm=FakeSageMaker(served=V3)).on_event(EVENT)
        self.assertEqual((result["status"], result["reason"]), ("skipped", "already served"))
        self.assertEqual(self.sm.calls, [])

    def test_an_endpoint_that_is_updating_is_left_alone(self):
        result = self.deployer(sm=FakeSageMaker(status="Updating")).on_event(EVENT)
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(self.sm.calls, [])

    def test_other_groups_and_statuses_are_ignored(self):
        event = json.loads(json.dumps(EVENT))
        event["detail"]["ModelApprovalStatus"] = "PendingManualApproval"
        self.assertEqual(self.deployer().on_event(event)["status"], "skipped")
        event["detail"].update(ModelApprovalStatus="Approved", ModelPackageGroupName="someone-else")
        self.assertEqual(self.deployer().on_event(event)["status"], "skipped")

    def test_a_failed_smoke_test_switches_back(self):
        result = self.deployer(runtime=FakeRuntime(body=b"<html>500</html>")).on_event(EVENT)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.sm.endpoint_config, "tlc-eta-config-1")
        self.assertEqual(self.ssm.values[ENV["PARAM_CURRENT"]], "none", "current is written only after a smoke test passed")

    def test_rollback_deploys_the_previous_version(self):
        ssm = FakeSSM()
        ssm.values[ENV["PARAM_PREVIOUS"]] = V2
        result = self.deployer(sm=FakeSageMaker(served=V3), ssm=ssm).rollback()
        self.assertEqual((result["status"], result["model_package_arn"]), ("rolled_back", V2))
        self.assertEqual(ssm.values[ENV["PARAM_PREVIOUS"]], V2, "a second rollback must not bring the replaced version back")
        self.assertEqual(ssm.values[ENV["PARAM_CURRENT"]], V2)

    def test_a_slow_update_fails_without_writing_current(self):
        sm = FakeSageMaker()

        class SlowWaiter:
            def wait(self, **kwargs):
                raise RuntimeError("Waiter EndpointInService failed: Max attempts exceeded")
        sm.get_waiter = lambda name: SlowWaiter()
        result = self.deployer(sm=sm).on_event(EVENT)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.ssm.values[ENV["PARAM_CURRENT"]], "none")

    def test_rollback_without_a_previous_version_does_nothing(self):
        self.assertEqual(self.deployer().rollback()["status"], "skipped")


if __name__ == "__main__":
    unittest.main()
