"""Lab step 4c: approval is a separate role. The trainer is refused, the approver succeeds.

    python -m steps.approve --which current            approve «current» as the approver role
    python -m steps.approve --which candidate --as trainer   try it as the trainer (expect AccessDenied)

Both roles come from the stack registry: name("trainer") may register versions and never approve
them, name("approver") may change the status of versions in name("eta") only. Your own
credentials only assume them (sts:AssumeRole); the change is recorded in CloudTrail under the
role session name «approve-<who>», which step 5 finds.
"""
import argparse
import sys

from botocore.exceptions import ClientError

from steps.common import assume, boto_session, latest, record, terraform_outputs


def main():
    p = argparse.ArgumentParser(prog="python -m steps.approve")
    p.add_argument("--which", choices=["current", "candidate"], required=True)
    p.add_argument("--as", dest="who", choices=["approver", "trainer"], default="approver")
    p.add_argument("--status", choices=["Approved", "Rejected"], default="Approved")
    p.add_argument("--note", default="test MAE and slices checked in evaluation.json")
    p.add_argument("--stage", default=None, help="ModelLifeCycle stage, e.g. staging (homework 3 asks it for the candidate)")
    a = p.parse_args()
    out = terraform_outputs()
    arn = latest("registry", which=a.which)["model_package_arn"]
    try:
        session = assume(boto_session(), out["roles"][a.who], f"approve-{a.who}")
    except ClientError as e:
        sys.exit(f"could not take the role {a.who} (sts:AssumeRole): {e.response['Error']['Message']}\n"
                 "this is NOT the check of the lab: your own login may not assume roles of the stack; "
                 "in the course account ask the teacher")
    try:
        request = {"ModelPackageArn": arn, "ModelApprovalStatus": a.status, "ApprovalDescription": a.note}
        if a.stage:
            request["ModelLifeCycle"] = {"Stage": a.stage, "StageStatus": a.status, "StageDescription": a.note}
        session.client("sagemaker").update_model_package(**request)
    except ClientError as e:
        code = e.response["Error"]["Code"]
        print(f"{a.who}: {code}: {e.response['Error']['Message']}")
        record("approval", {"which": a.which, "who": a.who, "status": a.status, "result": code, "arn": arn})
        sys.exit(0 if a.who == "trainer" and code == "AccessDeniedException" else 1)
    if a.who == "trainer":
        session.client("sagemaker").update_model_package(ModelPackageArn=arn, ModelApprovalStatus="PendingManualApproval")
        sys.exit("ERROR: the trainer changed the status, so the Deny of the stack registry is missing "
                 "(make plan && make up); the status was set back to PendingManualApproval")
    status = session.client("sagemaker").describe_model_package(ModelPackageName=arn)["ModelApprovalStatus"]
    record("approval", {"which": a.which, "who": a.who, "status": status, "result": "ok", "arn": arn})
    print(f"{arn}: {status} by {a.who}")


if __name__ == "__main__":
    main()
