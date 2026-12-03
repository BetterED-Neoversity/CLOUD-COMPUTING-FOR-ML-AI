"""Step 2: approve a version as the approver role of Topic 5, the same separation of duties as there.

    python scripts/approve.py --package <arn> [--registry ../../homework/dz3-deployment-inference/registry]

Your session only takes the role <prefix>-approver of the stack registry (sts:AssumeRole); CloudTrail
records the change under the session name approve-approver. The event «Approved» starts the CD function.
"""
import argparse
import json
import os
import subprocess

import boto3


def approver_arn(registry):
    out = subprocess.run(["terraform", f"-chdir={registry}", "output", "-json", "roles"],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out)["approver"]


def approve(package, registry, note, region=None):
    """Approve the version as the approver role; scripts/checkpoint.py uses it too."""
    region = region or os.environ.get("AWS_REGION", "us-east-1")
    c = boto3.client("sts", region_name=region).assume_role(
        RoleArn=approver_arn(registry), RoleSessionName="approve-approver", DurationSeconds=900)["Credentials"]
    sm = boto3.Session(aws_access_key_id=c["AccessKeyId"], aws_secret_access_key=c["SecretAccessKey"],
                       aws_session_token=c["SessionToken"], region_name=region).client("sagemaker")
    sm.update_model_package(ModelPackageArn=package, ModelApprovalStatus="Approved", ApprovalDescription=note)
    return sm.describe_model_package(ModelPackageName=package)["ModelApprovalStatus"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--package", required=True, help="ARN of the version (make pending shows it)")
    parser.add_argument("--registry", default="../../homework/dz3-deployment-inference/registry")
    parser.add_argument("--note", default="Topic 7: reproduces v1 (make compare-v1)")
    args = parser.parse_args()
    status = approve(args.package, args.registry, args.note)
    print(json.dumps({"package": args.package, "status": status, "session": "approve-approver"}))


if __name__ == "__main__":
    main()
