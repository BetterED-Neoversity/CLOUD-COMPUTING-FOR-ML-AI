"""Why did the last failed execution of the pipeline fail? Steps, reasons, the last log lines.

    python scripts/why_failed.py --pipeline tlc-eta-train

The step list gives FailureReason; for a job step the log of the job says more:
the last ERROR lines come from Logs Insights over /aws/sagemaker/ProcessingJobs
and /aws/sagemaker/TrainingJobs (the log groups of core, Topic 2).
"""
import argparse
import json
import time

import boto3

QUERY = "fields @timestamp, @logStream, @message | filter @logStream like /{job}/ | filter @message like /(?i)(error|failed|traceback)/ | sort @timestamp desc | limit 20"
GROUPS = {"ProcessingJob": "/aws/sagemaker/ProcessingJobs", "TrainingJob": "/aws/sagemaker/TrainingJobs"}


def last_failed(sm, pipeline):
    executions = sm.list_pipeline_executions(PipelineName=pipeline, MaxResults=20)["PipelineExecutionSummaries"]
    return next((e for e in executions if e["PipelineExecutionStatus"] == "Failed"), None)


def logs_insights(logs, group, job, minutes=180):
    end = int(time.time())
    query = logs.start_query(logGroupName=group, startTime=end - minutes * 60, endTime=end, queryString=QUERY.format(job=job))
    while True:
        result = logs.get_query_results(queryId=query["queryId"])
        if result["status"] in ("Complete", "Failed", "Cancelled", "Timeout"):
            return [{f["field"]: f["value"] for f in row} for row in result["results"]]
        time.sleep(2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pipeline", required=True)
    args = parser.parse_args()
    sm, logs = boto3.client("sagemaker"), boto3.client("logs")
    execution = last_failed(sm, args.pipeline)
    if not execution:
        print(json.dumps({"pipeline": args.pipeline, "failed_executions": 0}))
        return
    report = {"execution": execution["PipelineExecutionArn"], "name": execution.get("PipelineExecutionDisplayName"), "steps": []}
    steps = sm.list_pipeline_execution_steps(PipelineExecutionArn=execution["PipelineExecutionArn"])["PipelineExecutionSteps"]
    for step in steps:
        item = {"step": step["StepName"], "status": step["StepStatus"], "reason": step.get("FailureReason")}
        for kind, group in GROUPS.items():
            job = step.get("Metadata", {}).get(kind, {}).get("Arn")
            if job and step["StepStatus"] == "Failed":
                item["job"] = job.rsplit("/", 1)[-1]
                item["log_lines"] = [r.get("@message", "")[:300] for r in logs_insights(logs, group, item["job"])]
        report["steps"].append(item)
    print(json.dumps(report, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
