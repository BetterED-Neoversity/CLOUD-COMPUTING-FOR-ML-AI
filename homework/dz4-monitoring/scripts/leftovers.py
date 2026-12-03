"""What homework 4 may leave behind after `make down` (read-only).

    python3 scripts/leftovers.py > evidence/leftovers.txt   # --prefix and --endpoint default to TLC_NAME_PREFIX

Every line ends with `gone` or `EXISTS`. Custom metrics are listed but cannot be deleted:
CloudWatch meters a custom metric only in the hours it receives points, and a metric without
new points drops out of list-metrics after two weeks.
"""
import argparse
import os
import sys
from pathlib import Path

# tlc_prep.naming: the library of Topic 2 in the folder next to this topic; homework 4 keeps
# its own copy in tlc_prep/, and its Makefile puts that folder on PYTHONPATH
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "t02-iac-containers" / "tlc-prep" / "src"))
from tlc_prep.naming import name, name_prefix  # noqa: E402


def check(cw, sm, sch, events, sns, prefix, endpoint):
    lines = []

    def line(what, count):
        lines.append(f"{what}: {'gone' if count == 0 else 'EXISTS (' + str(count) + ')'}")

    alarms = cw.describe_alarms(AlarmNamePrefix=f"{prefix}-eta", AlarmTypes=["MetricAlarm", "CompositeAlarm"])
    line(f"alarms {prefix}-eta*", len(alarms.get("MetricAlarms", [])) + len(alarms.get("CompositeAlarms", [])))
    dashboards = cw.list_dashboards(DashboardNamePrefix=f"{prefix}-eta").get("DashboardEntries", [])
    line(f"dashboard {prefix}-eta*", len(dashboards))
    # only the detector of your endpoint: in the course account the others belong to the group
    detectors = cw.describe_anomaly_detectors(Namespace="AWS/SageMaker", MetricName="Invocations",
                                              Dimensions=[{"Name": "EndpointName", "Value": endpoint}]).get("AnomalyDetectors", [])
    line(f"anomaly detector on Invocations of {endpoint}", len(detectors))
    pipelines = sm.list_pipelines(PipelineNamePrefix=f"{prefix}-eta-monitor").get("PipelineSummaries", [])
    line(f"pipeline {prefix}-eta-monitor", len(pipelines))
    endpoints = sm.list_endpoints(NameContains=endpoint).get("Endpoints", [])
    line(f"endpoint {endpoint}*", len(endpoints))
    broken = sm.list_models(NameContains=f"{endpoint}-broken").get("Models", [])
    line(f"incident models {endpoint}-broken*", len(broken))
    schedules = sch.list_schedules(NamePrefix=f"{prefix}-").get("Schedules", [])
    line(f"schedules {prefix}-* (replay and monitoring)", len([s for s in schedules if s.get("State") == "ENABLED"]))
    rules = events.list_rules(NamePrefix=f"{prefix}-eta-retrain").get("Rules", [])
    line(f"rule {prefix}-eta-retrain*", len(rules))
    # every page: one account holds the topics of the whole cohort
    topics = [t for page in sns.get_paginator("list_topics").paginate() for t in page.get("Topics", [])
              if t["TopicArn"].endswith(f":{prefix}-observe-alerts")]
    line(f"topic {prefix}-observe-alerts", len(topics))
    metrics = cw.list_metrics(Namespace=f"{prefix}/eta-monitor").get("Metrics", []) + \
        cw.list_metrics(Namespace=f"{prefix}/eta-front").get("Metrics", [])
    lines.append(f"custom metrics {prefix}/eta-*: {len(metrics)} (cannot be deleted; no new points means no new cost)")
    return lines


def remove_detector(cw, prefix, endpoint, variant):
    """Remove the detector after the alarm is gone, so CloudWatch cannot recreate it."""
    alarm = cw.describe_alarms(AlarmNames=[f"{prefix}-eta-invocations-anomaly"])
    if alarm.get("MetricAlarms"):
        raise SystemExit("Destroy the Invocations alarm before removing its anomaly detector.")
    dimensions = {"EndpointName": endpoint, "VariantName": variant}
    metric = {
        "Namespace": "AWS/SageMaker",
        "MetricName": "Invocations",
        "Dimensions": [{"Name": key, "Value": value} for key, value in dimensions.items()],
    }
    detectors = cw.describe_anomaly_detectors(**metric).get("AnomalyDetectors", [])
    for detector in detectors:
        found = {d["Name"]: d["Value"] for d in detector.get("Dimensions", [])}
        if found == dimensions and detector.get("Stat") == "Sum":
            cw.delete_anomaly_detector(SingleMetricAnomalyDetector={**metric, "Stat": "Sum"})
            break


def main(argv=None, clients=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--prefix", default=name_prefix(), help="default: TLC_NAME_PREFIX or tlc")
    p.add_argument("--endpoint", default=name("eta"), help="default: <prefix>-eta")
    p.add_argument("--variant", default=os.environ.get("VARIANT", "AllTraffic"))
    p.add_argument("--delete-detector", action="store_true", help="remove the residual Invocations detector after teardown")
    a = p.parse_args(argv)
    if clients is None:
        import boto3

        clients = [boto3.client(s) for s in ("cloudwatch", "sagemaker", "scheduler", "events", "sns")]
    if a.delete_detector:
        remove_detector(clients[0], a.prefix, a.endpoint, a.variant)
    lines = check(*clients, a.prefix, a.endpoint)
    print("\n".join(lines))
    return lines


if __name__ == "__main__":
    main()
