"""Observability evidence of homework 2 (basic level).

    python -m launch.evidence

- evidence/list-tags-jobs.json: tags course, component, owner of every job (describe-* does not return tags);
- evidence/logs-insights-validator.csv and evidence/logs-insights-jobs.csv: the two saved queries of the train stack;
- evidence/training-metrics.csv and .png: CPUUtilization and MemoryUtilization of the first training job, Host = <job>/algo-1;
- evidence/cloudtrail-create-training-job.json: who created the training jobs and with which role.
"""
import argparse
import csv
import datetime as dt
import json
import time

from launch.common import TOPIC, boto_session, load_jobs, terraform_outputs

EVIDENCE = TOPIC / "evidence"


def all_jobs(boto):
    sm, arns = boto.client("sagemaker"), []
    for item in load_jobs().get("training", []):
        arns.append(sm.describe_training_job(TrainingJobName=item["job_name"])["TrainingJobArn"])
    for kind in ("features", "evaluation"):
        for item in load_jobs().get(kind, []):
            arns.append(sm.describe_processing_job(ProcessingJobName=item["job_name"])["ProcessingJobArn"])
    return sorted(set(arns))


def list_tags(boto):
    sm = boto.client("sagemaker")
    result = {arn: {t["Key"]: t["Value"] for t in sm.list_tags(ResourceArn=arn)["Tags"]} for arn in all_jobs(boto)}
    (EVIDENCE / "list-tags-jobs.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    missing = [arn for arn, tags in result.items() if not {"course", "component", "owner"} <= tags.keys()]
    print(f"tags: {len(result)} jobs, without course/component/owner: {missing or 'none'}")


def logs_insights(boto, query_name, log_groups, path, days=14):
    logs = boto.client("logs")
    definition = next(q for q in logs.describe_query_definitions(queryDefinitionNamePrefix=query_name)["queryDefinitions"]
                      if q["name"] == query_name)
    end = int(time.time())
    qid = logs.start_query(logGroupNames=log_groups, startTime=end - days * 86400, endTime=end,
                           queryString=definition["queryString"])["queryId"]
    while (r := logs.get_query_results(queryId=qid))["status"] in ("Scheduled", "Running"):
        time.sleep(2)
    rows = [{f["field"]: f["value"] for f in row} for row in r["results"]]
    with open(path, "w", newline="", encoding="utf-8") as f:
        fields = sorted({k for row in rows for k in row if not k.startswith("@ptr")})
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{query_name}: {len(rows)} rows -> {path.name}")


def training_metrics(boto):
    item = next(t for t in load_jobs()["training"] if t.get("status") == "Completed")
    d = boto.client("sagemaker").describe_training_job(TrainingJobName=item["job_name"])
    start, end = d["TrainingStartTime"], d["TrainingEndTime"] + dt.timedelta(minutes=2)
    host = f"{item['job_name']}/algo-1"
    queries = [{"Id": m.lower(), "MetricStat": {"Metric": {"Namespace": "/aws/sagemaker/TrainingJobs", "MetricName": m,
                                                           "Dimensions": [{"Name": "Host", "Value": host}]},
                                                 "Period": 60, "Stat": "Average"}}
               for m in ("CPUUtilization", "MemoryUtilization", "DiskUtilization")]
    r = boto.client("cloudwatch").get_metric_data(MetricDataQueries=queries, StartTime=start, EndTime=end)
    series = {m["Id"]: dict(zip(m["Timestamps"], m["Values"])) for m in r["MetricDataResults"]}
    stamps = sorted({t for s in series.values() for t in s})
    with open(EVIDENCE / "training-metrics.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["timestamp", *series])
        for t in stamps:
            w.writerow([t.isoformat(), *(series[k].get(t, "") for k in series)])
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(8, 3.5))
        for k, s in series.items():
            ax.plot(sorted(s), [s[t] for t in sorted(s)], marker="o", label=k)
        ax.set_title(f"{host}: середнє за хвилину, %")
        ax.legend()
        fig.tight_layout()
        fig.savefig(EVIDENCE / "training-metrics.png", dpi=120)
    except ImportError:
        print("matplotlib is not installed: only the CSV is saved")
    print(f"metrics of {host}: {len(stamps)} points")


def own_events(events, own):
    """CreateTrainingJob events of the jobs in evidence/jobs.json: the course account is shared by the cohort."""
    slim = []
    for e in events:
        body = json.loads(e["CloudTrailEvent"])
        params = body.get("requestParameters") or {}  # null in some events
        if params.get("trainingJobName") not in own:
            continue
        slim.append({"time": e["EventTime"].isoformat(), "user": body["userIdentity"].get("arn"),
                     "job": params["trainingJobName"], "role": params.get("roleArn"), "error": body.get("errorCode")})
        if len(slim) == len(own):
            break
    return slim


def cloudtrail(boto):
    own = {item["job_name"] for item in load_jobs().get("training", [])}
    pages = boto.client("cloudtrail").get_paginator("lookup_events").paginate(
        LookupAttributes=[{"AttributeKey": "EventName", "AttributeValue": "CreateTrainingJob"}],
        PaginationConfig={"MaxItems": 1000})
    slim = own_events((e for page in pages for e in page["Events"]), own)
    (EVIDENCE / "cloudtrail-create-training-job.json").write_text(json.dumps(slim, indent=2), encoding="utf-8")
    print(f"CreateTrainingJob events of your {len(own)} training jobs: {len(slim)}")
    if len(slim) < len(own):
        print("Event history shows a call a few minutes after it: run make evidence again later")


def main():
    argparse.ArgumentParser(prog="python -m launch.evidence", description=__doc__.splitlines()[0]).parse_args()
    out = terraform_outputs()
    boto = boto_session()
    list_tags(boto)
    logs_insights(boto, out["query_validator_name"], [out["validator_log_group"]], EVIDENCE / "logs-insights-validator.csv")
    logs_insights(boto, out["query_jobs_name"], ["/aws/sagemaker/ProcessingJobs", "/aws/sagemaker/TrainingJobs"],
                  EVIDENCE / "logs-insights-jobs.csv")
    training_metrics(boto)
    cloudtrail(boto)


if __name__ == "__main__":
    main()
