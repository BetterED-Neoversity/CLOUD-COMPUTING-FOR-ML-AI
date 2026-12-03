"""Approval is a separate role: the approver sets the status of a version, the trainer is refused.

    python -m steps.approve --which candidate --stage staging   the newest PendingManualApproval version
    python -m steps.approve --which current                     the oldest version that is not Rejected
    python -m steps.approve --arn <ARN>                         one version (make start uses it)
    python -m steps.approve --which candidate --as trainer      try it as the trainer (expect AccessDenied)

Both roles come from the stack registry (./registry): the trainer registers versions and never approves
them, the approver changes the status of versions of your group only. Your own credentials only assume
them (sts:AssumeRole); the change is recorded in CloudTrail under the role session name «approve-<who>».
The version is found in the group itself, so it does not matter who registered it.
"""
import argparse
import sys

from botocore.exceptions import ClientError

from steps.common import assume, boto_session, record, terraform_outputs


def versions(sagemaker, group):
    """(arn, number, status) of every version of the group, oldest first."""
    found = []
    for page in sagemaker.get_paginator("list_model_packages").paginate(ModelPackageGroupName=group):
        found += [(p["ModelPackageArn"], int(p["ModelPackageArn"].rsplit("/", 1)[-1]), p["ModelApprovalStatus"])
                  for p in page["ModelPackageSummaryList"]]
    return sorted(found, key=lambda v: v[1])


def pick(found, which):
    """The ARN «current» (the oldest version that is not Rejected) or «candidate» (the newest one waiting for approval)."""
    if which == "current":
        wanted = [v for v in found if v[2] != "Rejected"]
        return wanted[0][0] if wanted else None
    wanted = [v for v in found if v[2] == "PendingManualApproval"]
    return wanted[-1][0] if wanted else None


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m steps.approve")
    p.add_argument("--which", choices=["current", "candidate"], default="candidate")
    p.add_argument("--arn", default=None, help="the version to change; without it --which picks one from the group")
    p.add_argument("--as", dest="who", choices=["approver", "trainer"], default="approver")
    p.add_argument("--status", choices=["Approved", "Rejected"], default="Approved")
    p.add_argument("--note", default="test MAE and slices checked in evaluation.json")
    p.add_argument("--stage", default=None, help="ModelLifeCycle stage, e.g. staging (the homework asks it for the candidate)")
    a = p.parse_args(argv)
    out, boto = terraform_outputs(), boto_session()
    arn = a.arn or pick(versions(boto.client("sagemaker"), out["model_package_group"]["name"]), a.which)
    if not arn:
        sys.exit(f"no {a.which} version in {out['model_package_group']['name']}: `make versions` shows what the group has, `make start` creates what is missing")
    try:
        session = assume(boto, out["roles"][a.who], f"approve-{a.who}")
    except ClientError as e:
        sys.exit(f"could not take the role {a.who} (sts:AssumeRole): {e.response['Error']['Message']}\n"
                 "your own login may not assume roles of the stack; in the course account ask the teacher")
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
        sys.exit("ERROR: the trainer changed the status, so the Deny of the stack registry is missing; "
                 "the status was set back to PendingManualApproval")
    status = session.client("sagemaker").describe_model_package(ModelPackageName=arn)["ModelApprovalStatus"]
    record("approval", {"which": a.which, "who": a.who, "status": status, "result": "ok", "arn": arn})
    print(f"{arn}: {status} by {a.who}")


if __name__ == "__main__":
    main()
