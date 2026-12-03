"""CD of the model: an Approved version of the group goes to the serverless endpoint.

Entry point of the function name("eta-deploy") on the image target lambda of tlc-prep
(image_config.command = ["tlc_prep.cd_deploy.handler"]). Two kinds of event:

- «SageMaker Model Package State Change» from EventBridge, ModelApprovalStatus = Approved;
- {"action": "rollback"}, invoked directly: deploy the ARN in Parameter Store.

SageMaker may send more than one event for one change, and a person may approve twice,
so every decision is checked against the endpoint first: a version that is already
served, or an endpoint that is still updating, is skipped with a log line.

    deploy: CreateModel -> CreateEndpointConfig (same variant name) -> UpdateEndpoint
            -> wait InService -> one smoke request -> Parameter Store
    smoke failed: UpdateEndpoint back to the previous endpoint config

CreateModel gets ModelPackageName and an explicit Environment: the environment of the package's
container plus TLC_MODEL_PACKAGE_ARN, which the serving container of Topic 5 echoes in every
answer (the prediction log of Topic 6 reads it). The API reference does not say whether an
Environment next to ModelPackageName merges with the package's own or replaces it, so the merge
is done here.

Environment: ENDPOINT_NAME, VARIANT_NAME, MODEL_PACKAGE_GROUP, MODEL_ROLE_ARN,
PARAM_PREVIOUS, PARAM_CURRENT, SMOKE_PAYLOAD, SMOKE_CONTENT_TYPE, TLC_NAME_PREFIX,
TLC_OWNER, WAIT_DELAY_S, WAIT_ATTEMPTS.
"""
import json
import logging
import os
import time

from tlc_prep.naming import course_tags, name

logger = logging.getLogger()
logger.setLevel(logging.INFO)

BUSY = {"Creating", "Updating", "SystemUpdating", "RollingBack", "Deleting"}
NONE = "none"


def _log(decision, **fields):
    # The function writes JSON logs (logging_config): extra fields become keys of the record.
    logger.info(decision, extra={"decision": decision, **fields})


class Deployer:
    def __init__(self, sagemaker, runtime, ssm, env=None):
        self.sm, self.runtime, self.ssm = sagemaker, runtime, ssm
        env = env or os.environ
        self.endpoint = env["ENDPOINT_NAME"]
        self.variant = env.get("VARIANT_NAME", "AllTraffic")
        self.group = env["MODEL_PACKAGE_GROUP"]
        self.role = env["MODEL_ROLE_ARN"]
        self.param_previous = env["PARAM_PREVIOUS"]
        self.param_current = env["PARAM_CURRENT"]
        self.smoke_payload = env.get("SMOKE_PAYLOAD", "")
        self.smoke_type = env.get("SMOKE_CONTENT_TYPE", "application/json")
        self.wait_delay = int(env.get("WAIT_DELAY_S", "15"))
        self.wait_attempts = int(env.get("WAIT_ATTEMPTS", "24"))

    # ------------------------------------------------------------- what is served now

    def served(self):
        endpoint = self.sm.describe_endpoint(EndpointName=self.endpoint)
        config = self.sm.describe_endpoint_config(EndpointConfigName=endpoint["EndpointConfigName"])
        variant = next(v for v in config["ProductionVariants"] if v["VariantName"] == self.variant)
        model = self.sm.describe_model(ModelName=variant["ModelName"])
        container = model.get("PrimaryContainer") or model["Containers"][0]
        return endpoint, config, variant, container.get("ModelPackageName")

    def container_environment(self, arn):
        """The environment of the package's container with the ARN of the package added."""
        package = self.sm.describe_model_package(ModelPackageName=arn)
        containers = package.get("InferenceSpecification", {}).get("Containers", [])
        environment = dict(containers[0].get("Environment", {})) if containers else {}
        return {**environment, "TLC_MODEL_PACKAGE_ARN": arn}

    # ------------------------------------------------------------- entry points

    def on_event(self, event):
        detail = event.get("detail", {})
        arn = detail.get("ModelPackageArn")
        if detail.get("ModelApprovalStatus") != "Approved" or detail.get("ModelPackageGroupName") != self.group:
            _log("skipped", reason="not an approval in the group", model_package_arn=arn)
            return {"status": "skipped", "reason": "not an approval in the group", "model_package_arn": arn}
        return self.deploy(arn)

    def rollback(self):
        arn = self.ssm.get_parameter(Name=self.param_previous)["Parameter"]["Value"]
        if arn == NONE:
            _log("skipped", reason="no previous version in Parameter Store")
            return {"status": "skipped", "reason": "no previous version in Parameter Store"}
        # a rollback keeps previous as it is: a second rollback must not bring the bad version back
        result = self.deploy(arn, keep_previous=True)
        if result["status"] == "deployed":
            result["status"] = "rolled_back"
        return result

    # ------------------------------------------------------------- the deploy

    def deploy(self, arn, keep_previous=False):
        endpoint, config, variant, current = self.served()
        if endpoint["EndpointStatus"] in BUSY:
            _log("skipped", reason=f"endpoint is {endpoint['EndpointStatus']}", model_package_arn=arn)
            return {"status": "skipped", "reason": f"endpoint is {endpoint['EndpointStatus']}", "model_package_arn": arn}
        if current == arn:
            _log("skipped", reason="already served", model_package_arn=arn)
            return {"status": "skipped", "reason": "already served", "model_package_arn": arn}

        version = arn.rsplit("/", 1)[-1]
        stamp = time.strftime("%Y%m%d%H%M%S", time.gmtime())
        model_name = name(f"eta-v{version}-{stamp}")
        self.sm.create_model(ModelName=model_name, ExecutionRoleArn=self.role,
                             PrimaryContainer={"ModelPackageName": arn, "Environment": self.container_environment(arn)},
                             Tags=course_tags("serve"))
        new_variant = {"VariantName": self.variant, "ModelName": model_name}
        for key in ("ServerlessConfig", "InstanceType", "InitialInstanceCount", "InitialVariantWeight"):
            if key in variant:
                new_variant[key] = variant[key]
        new_config = name(f"eta-v{version}-{stamp}")
        self.sm.create_endpoint_config(EndpointConfigName=new_config, ProductionVariants=[new_variant],
                                       Tags=course_tags("serve"))

        # Remember what to roll back to before anything changes.
        if not keep_previous:
            self.ssm.put_parameter(Name=self.param_previous, Value=current or NONE, Type="String", Overwrite=True)
        self.sm.update_endpoint(EndpointName=self.endpoint, EndpointConfigName=new_config)
        _log("updating", model_package_arn=arn, previous=current, endpoint_config=new_config)
        if not self.wait():
            # The endpoint keeps updating on its own; current is not written until a smoke test passes.
            _log("failed", reason="endpoint not InService before the waiter gave up", model_package_arn=arn)
            return {"status": "failed", "reason": "endpoint not InService before the waiter gave up",
                    "model_package_arn": arn, "previous": current, "endpoint_config": new_config}

        ok, detail = self.smoke()
        if not ok:
            self.sm.update_endpoint(EndpointName=self.endpoint, EndpointConfigName=config["EndpointConfigName"])
            _log("rolled_back", reason=f"smoke test failed: {detail}", model_package_arn=arn,
                 endpoint_config=config["EndpointConfigName"])
            self.wait()
            return {"status": "failed", "reason": f"smoke test failed: {detail}", "model_package_arn": arn,
                    "previous": current, "endpoint_config": config["EndpointConfigName"]}

        self.ssm.put_parameter(Name=self.param_current, Value=arn, Type="String", Overwrite=True)
        _log("deployed", model_package_arn=arn, previous=current, endpoint_config=new_config, smoke=detail)
        return {"status": "deployed", "reason": "smoke test passed", "model_package_arn": arn,
                "previous": current, "endpoint_config": new_config}

    def wait(self):
        # The state-change event of serverless endpoints is not documented: wait here.
        try:
            self.sm.get_waiter("endpoint_in_service").wait(
                EndpointName=self.endpoint, WaiterConfig={"Delay": self.wait_delay, "MaxAttempts": self.wait_attempts})
        except Exception as exc:  # botocore WaiterError: too slow or the update failed
            _log("waiter", reason=f"{type(exc).__name__}: {exc}")
            return False
        return True

    def smoke(self):
        if not self.smoke_payload:
            return True, "no payload configured"
        try:
            response = self.runtime.invoke_endpoint(EndpointName=self.endpoint, ContentType=self.smoke_type,
                                                    Body=self.smoke_payload.encode())
            body = response["Body"].read()
            json.loads(body)
        except Exception as exc:  # any answer that is not JSON fails the smoke test
            return False, f"{type(exc).__name__}: {exc}"
        return True, body.decode()[:200]


def handler(event, context=None):
    import boto3  # in the Lambda base image

    deployer = Deployer(boto3.client("sagemaker"), boto3.client("sagemaker-runtime"), boto3.client("ssm"))
    if event.get("action") == "rollback":
        return deployer.rollback()
    return deployer.on_event(event)
