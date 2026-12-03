"""Write a synthetic CloudTrail sample for the backup path of homework 5 (no AWS account).

    python scripts/make_trail_sample.py [--out data/trail-sample]

The layout and the record format are those of a trail in S3, so DuckDB answers the same two
audit questions as Athena. Every record is synthetic: additionalEventData.sampleKind = synthetic,
the account is 111122223333, IP addresses are from the documentation range 192.0.2.0/24.
"""
import argparse
import os
import gzip
import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ACCOUNT = "111122223333"
REGION = "us-east-1"
PREFIX = "tlc"
MODELS = "tlc-models-student-12345"
KB = f"arn:aws:bedrock:{REGION}:{ACCOUNT}:knowledge-base/KBSTUDENT1"
GUARDRAIL = f"arn:aws:bedrock:{REGION}:{ACCOUNT}:guardrail/gr0student1"
PACKAGE_GROUP = f"arn:aws:sagemaker:{REGION}:{ACCOUNT}:model-package/{PREFIX}-eta"


def role(name, session):
    arn = f"arn:aws:iam::{ACCOUNT}:role/{name}"
    return {"type": "AssumedRole", "principalId": f"AROAEXAMPLE{sum(map(ord, name)):06d}:{session}",
            "arn": f"arn:aws:sts::{ACCOUNT}:assumed-role/{name}/{session}", "accountId": ACCOUNT,
            "sessionContext": {"sessionIssuer": {"type": "Role", "arn": arn, "accountId": ACCOUNT, "userName": name},
                               "attributes": {"mfaAuthenticated": "false", "creationDate": "2026-10-20T08:00:00Z"}}}


def record(when, source, name, identity, category, params=None, resources=None, error=None, read_only=False):
    item = {"eventVersion": "1.11", "userIdentity": identity, "eventTime": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "eventSource": source, "eventName": name, "awsRegion": REGION, "sourceIPAddress": "192.0.2.10",
            "userAgent": "aws-cli/2.32.0", "requestParameters": params or {}, "responseElements": None,
            "additionalEventData": {"sampleKind": "synthetic"}, "requestID": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{when}{name}r")),
            "eventID": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{when}{name}e")), "readOnly": read_only, "eventType": "AwsApiCall",
            "managementEvent": category == "Management", "recipientAccountId": ACCOUNT, "eventCategory": category,
            "resources": resources or []}
    if error:
        item["errorCode"], item["errorMessage"] = error, "User is not authorized to perform this action"
    return item


def events():
    t = datetime(2026, 10, 21, 9, 30, tzinfo=timezone.utc)
    operator, job = role(f"{PREFIX}-operator", "student"), role(f"{PREFIX}-sagemaker-job", "SageMaker")
    rag, admin = role(f"{PREFIX}-rag-api", "tlc-rag-api"), role("AWSReservedSSO_CourseStudent_0123456789abcdef", "student")
    out = [
        record(t, "sagemaker.amazonaws.com", "UpdateModelPackage", job, "Management",
               {"modelPackageArn": f"{PACKAGE_GROUP}/1", "modelApprovalStatus": "Approved"}, error="AccessDenied"),
        record(t + timedelta(minutes=4), "sagemaker.amazonaws.com", "UpdateModelPackage", operator, "Management",
               {"modelPackageArn": f"{PACKAGE_GROUP}/1", "modelApprovalStatus": "Approved",
                "approvalDescription": "evaluation.json verdict pass"}),
        record(t + timedelta(days=7), "sagemaker.amazonaws.com", "UpdateModelPackage", operator, "Management",
               {"modelPackageArn": f"{PACKAGE_GROUP}/2", "modelApprovalStatus": "Rejected"}),
        record(t + timedelta(days=1), "iam.amazonaws.com", "PutRolePolicy", admin, "Management",
               {"roleName": f"{PREFIX}-sagemaker-job", "policyName": f"{PREFIX}-sagemaker-job-registry"}),
        record(t + timedelta(days=14), "bedrock.amazonaws.com", "CreateGuardrail", admin, "Management",
               {"name": f"{PREFIX}-rag-guardrail"}),
    ]
    d = datetime(2026, 11, 4, 14, 0, tzinfo=timezone.utc)
    out += [
        record(d, "s3.amazonaws.com", "GetObject", job, "Data", {"bucketName": MODELS, "key": "runs/r1/model.tar.gz"},
               [{"ARN": f"arn:aws:s3:::{MODELS}/runs/r1/model.tar.gz", "type": "AWS::S3::Object"},
                {"ARN": f"arn:aws:s3:::{MODELS}", "type": "AWS::S3::Bucket"}], read_only=True),
        record(d + timedelta(minutes=2), "s3.amazonaws.com", "GetObject", admin, "Data",
               {"bucketName": MODELS, "key": "runs/r1/evaluation.json"},
               [{"ARN": f"arn:aws:s3:::{MODELS}/runs/r1/evaluation.json", "type": "AWS::S3::Object"},
                {"ARN": f"arn:aws:s3:::{MODELS}", "type": "AWS::S3::Bucket"}], read_only=True),
    ]
    for i in range(4):
        name = "RetrieveAndGenerate" if i % 2 else "Retrieve"
        out.append(record(d + timedelta(minutes=10 + i), "bedrock.amazonaws.com", name, rag, "Data",
                          {"knowledgeBaseId": "KBSTUDENT1"}, [{"ARN": KB, "type": "AWS::Bedrock::KnowledgeBase"}],
                          read_only=True))
    out.append(record(d + timedelta(minutes=20), "bedrock.amazonaws.com", "ApplyGuardrail", admin, "Data",
                      {"guardrailIdentifier": "gr0student1", "source": "INPUT"},
                      [{"ARN": GUARDRAIL, "type": "AWS::Bedrock::Guardrail"}], read_only=True))
    return out


def write(out_dir):
    by_day = {}
    for item in events():
        by_day.setdefault(item["eventTime"][:10], []).append(item)
    written = []
    for day, items in sorted(by_day.items()):
        folder = Path(out_dir) / "AWSLogs" / ACCOUNT / "CloudTrail" / REGION / day.replace("-", "/")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{ACCOUNT}_CloudTrail_{REGION}_{day.replace('-', '')}T0000Z_sample.json.gz"
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump({"Records": items}, f)
        written.append(path)
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "data" / "trail-sample"))
    args = parser.parse_args(argv)
    files = write(args.out)
    print(f"{len(files)} files, {len(events())} records → {os.path.relpath(args.out)}")


if __name__ == "__main__":
    main()
