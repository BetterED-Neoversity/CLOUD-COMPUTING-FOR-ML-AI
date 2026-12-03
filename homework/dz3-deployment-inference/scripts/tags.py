"""list-tags of the model, the endpoint config and the endpoint (homework 3, criterion on tags).

    python3 scripts/tags.py --endpoint tlc-eta --extra evidence/tags_realtime.json --out evidence/tags.json

SDK resources do not get default_tags of Terraform: each create call passed course_tags("serve").
This file proves it for the serverless endpoint; the real-time one is captured by make rt-up
before it is deleted (--extra).
"""
import argparse
import json
from pathlib import Path

REQUIRED = {"course", "component", "owner"}


def collect(sm, endpoint):
    e = sm.describe_endpoint(EndpointName=endpoint)
    config = sm.describe_endpoint_config(EndpointConfigName=e["EndpointConfigName"])
    arns = {"endpoint": e["EndpointArn"], "endpoint_config": config["EndpointConfigArn"]}
    for v in config["ProductionVariants"]:
        arns[f"model:{v['VariantName']}"] = sm.describe_model(ModelName=v["ModelName"])["ModelArn"]
    out = {}
    for kind, arn in arns.items():
        tags = {t["Key"]: t["Value"] for t in sm.list_tags(ResourceArn=arn)["Tags"]}
        out[kind] = {"arn": arn, "tags": tags, "missing": sorted(REQUIRED - set(tags))}
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--endpoint", required=True)
    p.add_argument("--extra", default=None)
    p.add_argument("--out", default="evidence/tags.json")
    a = p.parse_args(argv)
    import boto3

    result = {"serverless": collect(boto3.client("sagemaker"), a.endpoint)}
    if a.extra and Path(a.extra).exists():
        result["realtime_endpoint"] = json.loads(Path(a.extra).read_text(encoding="utf-8"))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    bad = [k for k, v in result["serverless"].items() if v["missing"]]
    print("all three tags on every resource" if not bad else f"missing tags on {bad}")


if __name__ == "__main__":
    main()
