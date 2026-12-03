"""What the lab left that costs money or blocks the next step, besides the stacks.

    python scripts/leftovers.py --pipeline tlc-eta-train

Running executions and their jobs cost until they end; a version in PendingManualApproval
costs nothing and stays for homework 4 on purpose.
"""
import argparse
import json

import boto3



def running_jobs(sm, pipeline):
    """Jobs of the steps that run now, found through the executions of this pipeline."""
    jobs = []
    for page in sm.get_paginator("list_pipeline_executions").paginate(PipelineName=pipeline):
        for execution in page["PipelineExecutionSummaries"]:
            if execution["PipelineExecutionStatus"] not in ("Executing", "Stopping"):
                continue
            for step in sm.list_pipeline_execution_steps(PipelineExecutionArn=execution["PipelineExecutionArn"])["PipelineExecutionSteps"]:
                for kind in ("ProcessingJob", "TrainingJob"):
                    job = step.get("Metadata", {}).get(kind, {}).get("Arn")
                    if job and step["StepStatus"] in ("Executing", "Starting"):
                        jobs.append(job.rsplit("/", 1)[-1])
    return jobs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pipeline", required=True)
    args = parser.parse_args()
    sm = boto3.client("sagemaker")
    group = args.pipeline.removesuffix("-train")
    try:
        executions = sm.list_pipeline_executions(PipelineName=args.pipeline, MaxResults=50)["PipelineExecutionSummaries"]
        exists = True
    except sm.exceptions.ResourceNotFound:  # make down deletes the pipeline: nothing of it can run
        executions, exists = [], False
    report = {
        "pipeline": "exists" if exists else "deleted",
        "running_executions": [e["PipelineExecutionArn"] for e in executions if e["PipelineExecutionStatus"] in ("Executing", "Stopping")],
        # only the jobs of this pipeline: the course account holds the jobs of the whole group
        "running_jobs": running_jobs(sm, args.pipeline) if exists else [],
        "pending_versions_kept_for_homework_4": [p["ModelPackageArn"] for p in sm.list_model_packages(
            ModelPackageGroupName=group, ModelApprovalStatus="PendingManualApproval")["ModelPackageSummaryList"]],
    }
    print(json.dumps(report, indent=2))
    busy = report["running_executions"] or report["running_jobs"]
    if busy:
        print("Something is still running: wait or stop it.")
    else:
        print("Nothing runs. The stacks and the pending version stay for Topic 8." if exists else "Nothing runs. The pipeline is deleted; the registry versions stay.")


if __name__ == "__main__":
    main()
