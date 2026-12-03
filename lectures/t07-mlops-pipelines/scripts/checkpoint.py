"""Checkpoint of Topic 7 for Topic 8: the state the lab leaves, built from ready/.

    python scripts/checkpoint.py --config out/config.json [--registry ../../homework/dz3-deployment-inference/registry]

Needs the stack pipeline (make up) and out/config.json with v1 (make config v1-config).
It uses the worked solution in ready/ (the same as in the lesson), not your skeleton:

1. upsert eta-train from ready/;
2. no version from the pipeline is Approved yet: start January (TestTo = 2025-01-24),
   wait, approve the version as the approver role of Topic 5 (scripts/approve.py), so the CD function deploys it;
3. no version is PendingManualApproval: start February, wait, leave it pending.

Each execution costs and lasts what the lesson gives for one execution of the pipeline.
Every run of the checkpoint passes a fresh RunTag, so a marker left by a failed run does not stop it.
"""
import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path

import boto3

HERE = Path(__file__).resolve().parent.parent
READY = HERE / "ready"


def pipeline_versions(sm, group, pipeline_arn, status, *, require_checksum=False, execution_arn=None):
    pages = sm.get_paginator("list_model_packages").paginate(
        ModelPackageGroupName=group, ModelApprovalStatus=status,
        SortBy="CreationTime", SortOrder="Descending",
    )
    found = []
    for page in pages:
        for package in page["ModelPackageSummaryList"]:
            arn = package["ModelPackageArn"]
            metadata = sm.describe_model_package(ModelPackageName=arn).get("CustomerMetadataProperties", {})
            execution = metadata.get("pipeline_execution_arn", "")
            if not execution.startswith(f"{pipeline_arn}/execution/"):
                continue
            if execution_arn and execution != execution_arn:
                continue
            if require_checksum and not metadata.get("package_sha256"):
                continue
            found.append(arn)
    return found


def run(sm, name, params, display):
    params = {**params, "RunTag": f"checkpoint-{time.strftime('%Y%m%d%H%M%S', time.gmtime())}"}
    arn = sm.start_pipeline_execution(PipelineName=name, PipelineExecutionDisplayName=display,
                                      PipelineParameters=[{"Name": k, "Value": v} for k, v in params.items()])["PipelineExecutionArn"]
    print(json.dumps({"started": display, "execution": arn}), flush=True)
    while True:
        status = sm.describe_pipeline_execution(PipelineExecutionArn=arn)["PipelineExecutionStatus"]
        if status not in ("Executing", "Stopping"):
            print(json.dumps({"execution": display, "status": status}), flush=True)
            if status != "Succeeded":
                sys.exit(f"{display} ended {status}: make why-failed")
            return arn
        time.sleep(60)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="out/config.json")
    parser.add_argument("--registry", default="../../homework/dz3-deployment-inference/registry")
    parser.add_argument("--require-checksum", action="store_true", help="recreate versions missing the Topic 6 checksum")
    args = parser.parse_args()
    sys.path.insert(0, str(HERE))
    sys.path.insert(0, str(HERE / "scripts"))
    from approve import approve  # noqa: E402
    from eta_train.config import load  # noqa: E402
    from eta_train.session import make_session  # noqa: E402
    from sagemaker.mlops.workflow import ParallelismConfiguration  # noqa: E402

    config = load(args.config)
    # the worked pipeline and step of ready/, not the skeleton
    spec = importlib.util.spec_from_file_location("ready_pipeline", READY / "eta_train" / "pipeline.py")
    pipeline_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pipeline_module)
    pipeline_module.STEPS = str(READY / "steps")
    tags = pipeline_module.tags

    pipeline = pipeline_module.build_pipeline(config, make_session(config), code_version="checkpoint")
    arn = pipeline.upsert(role_arn=config["pipeline_role_arn"], tags=tags(config, "pipeline"),
                          parallelism_config=ParallelismConfiguration(max_parallel_execution_steps=1))["PipelineArn"]
    sm = boto3.client("sagemaker", region_name=config["region"])
    group, name = config["model_package_group"], config["pipeline_name"]

    required = {"require_checksum": args.require_checksum}
    if not pipeline_versions(sm, group, arn, "Approved", **required):
        january_execution = run(sm, name, {"NewMonthManifest": "validated/manifests/green/2025-01.json", "TestTo": "2025-01-24"}, "checkpoint-january")
        pending = pipeline_versions(sm, group, arn, "PendingManualApproval", execution_arn=january_execution, **required)
        if not pending:
            sys.exit("January ended without a new version (GateFailed or a duplicate): make why-failed")
        january = pending[0]
        status = approve(january, args.registry, "checkpoint of Topic 7", config["region"])
        print(json.dumps({"package": january, "status": status, "session": "approve-approver",
                          "cd": "the rule eta-approved starts the CD function"}), flush=True)
    pending = pipeline_versions(sm, group, arn, "PendingManualApproval", **required)
    if not pending:
        february_execution = run(sm, name, {"NewMonthManifest": "validated/manifests/green/2025-02.json"}, "checkpoint-february")
        pending = pipeline_versions(sm, group, arn, "PendingManualApproval", execution_arn=february_execution, **required)
        if not pending:
            sys.exit("February ended without a new pending version: make why-failed")
    print(json.dumps({"pending": pending}))


if __name__ == "__main__":
    main()
