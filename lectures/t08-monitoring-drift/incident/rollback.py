"""Rollback through the CD path of Topic 7: deploy the previous approved model package again.

    python3 incident/rollback.py --parameter /tlc/eta/previous-model-package-arn --function tlc-eta-cd

The CD function of Topic 7 keeps the ARN of the previous approved model package in Parameter
Store (the output cd.rollback_parameter of its stack). It accepts {"action": "rollback"} and
deploys that ARN itself, so the rollback goes the same way as every deployment: smoke test
included, and recorded in CloudTrail. This script reads the parameter only to say where the
endpoint goes back to, and stops when there is no previous version; the call carries no ARN.
"""
import argparse
import json


def rollback(ssm, lam, parameter, function):
    arn = ssm.get_parameter(Name=parameter)["Parameter"]["Value"]
    if arn == "none":
        raise SystemExit("there is no previous version in Parameter Store: nothing to roll back to")
    payload = {"action": "rollback"}
    response = lam.invoke(FunctionName=function, InvocationType="RequestResponse", Payload=json.dumps(payload).encode())
    body = response["Payload"].read().decode() if hasattr(response["Payload"], "read") else response["Payload"]
    if response.get("FunctionError"):
        raise SystemExit(f"the CD function failed: {body}")
    if json.loads(body).get("status") != "rolled_back":
        raise SystemExit(f"the CD function did not roll back: {body}")
    return arn, body


def main(argv=None, ssm=None, lam=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--parameter", required=True, help="Parameter Store name of the rollback ARN (Topic 7)")
    p.add_argument("--function", required=True, help="name of the CD function (Topic 7)")
    a = p.parse_args(argv)
    if ssm is None or lam is None:
        import boto3

        from botocore.config import Config

        ssm = boto3.client("ssm")
        lam = boto3.client("lambda", config=Config(read_timeout=910, retries={"total_max_attempts": 1}))
    arn, body = rollback(ssm, lam, a.parameter, a.function)
    print(f"rolled back to {arn}\n{body}")


if __name__ == "__main__":
    main()
