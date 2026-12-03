#!/usr/bin/env bash
# Evidence of homework 4 (read-only calls). Needs monitor.env sourced and PREFIX set.
set -euo pipefail
mkdir -p evidence
p="${PREFIX:-tlc}"

aws cloudwatch describe-alarms --alarm-name-prefix "$p-eta" --alarm-types MetricAlarm CompositeAlarm --output json > evidence/alarms.json
for a in "$p-eta-cbd-fee-share" "$p-eta-mae-cbd" "$p-eta-drift-distance" "$p-eta-latency-p95" "$p-eta-invocations-anomaly" "$p-eta-retrain-needed" "$p-eta-service-degraded"; do
  aws cloudwatch describe-alarm-history --alarm-name "$a" --history-item-type StateUpdate --output json > "evidence/alarm-history-$a.json" || true
done
aws cloudwatch describe-anomaly-detectors --namespace AWS/SageMaker --metric-name Invocations \
  --dimensions Name=EndpointName,Value="$ENDPOINT" Name=VariantName,Value="$VARIANT" --output json > evidence/anomaly-detectors.json
aws cloudwatch get-dashboard --dashboard-name "$p-eta" --query DashboardBody --output text > evidence/dashboard.json
{ aws cloudwatch list-metrics --namespace "$p/eta-monitor" --output json; aws cloudwatch list-metrics --namespace "$p/eta-front" --output json; } > evidence/list-metrics.json
python3 -c "import json,sys; d=sys.stdin.read().replace('}\n{', '},\n{'); m=sum(len(x['Metrics']) for x in json.loads('['+d+']')); print(f'custom metrics: {m}')" < evidence/list-metrics.json | tee evidence/custom-metrics-count.txt

# the execution the alarm started: the newest execution of eta-train and its steps
exec_arn=$(aws sagemaker list-pipeline-executions --pipeline-name "$TRAIN_PIPELINE" --sort-by CreationTime --sort-order Descending \
  --query "PipelineExecutionSummaries[0].PipelineExecutionArn" --output text)
echo "$exec_arn" > evidence/retrain-execution-arn.txt
aws sagemaker describe-pipeline-execution --pipeline-execution-arn "$exec_arn" --output json > evidence/retrain-execution.json
aws sagemaker list-pipeline-parameters-for-execution --pipeline-execution-arn "$exec_arn" --output json > evidence/retrain-parameters.json
aws sagemaker list-pipeline-execution-steps --pipeline-execution-arn "$exec_arn" --output json > evidence/retrain-steps.json

# v3: the newest version of the model package group name("eta"), PendingManualApproval, with the window manifest in lineage
pkg=$(aws sagemaker list-model-packages --model-package-group-name "$p-eta" --sort-by CreationTime --sort-order Descending   --max-results 1 --query "ModelPackageSummaryList[0].ModelPackageArn" --output text)
aws sagemaker describe-model-package --model-package-name "$pkg" --output json > evidence/model-package-v3.json

# who started it and who changed the endpoint (CloudTrail Event history, management events of 90 days):
# only the last 7 days and only events that name your pipeline or endpoint, not other students'
since=$(python3 -c "import datetime as d; print((d.datetime.now(d.timezone.utc)-d.timedelta(days=7)).strftime('%Y-%m-%dT%H:%M:%SZ'))")
aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=StartPipelineExecution --start-time "$since" \
  --query "Events[?contains(CloudTrailEvent, '$TRAIN_PIPELINE')]" --output json > evidence/cloudtrail-start-pipeline.json
aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=UpdateEndpoint --start-time "$since" \
  --query "Events[?contains(CloudTrailEvent, '$ENDPOINT')]" --output json > evidence/cloudtrail-update-endpoint.json

# the newest monitoring job: Pipelines name it pipelines-<execution>-…, so it is found through the steps
mon=$(aws sagemaker list-pipeline-executions --pipeline-name "$MONITOR_PIPELINE" --sort-by CreationTime --sort-order Descending \
  --query "PipelineExecutionSummaries[0].PipelineExecutionArn" --output text)
job_arn=$(aws sagemaker list-pipeline-execution-steps --pipeline-execution-arn "$mon" \
  --query "PipelineExecutionSteps[0].Metadata.ProcessingJob.Arn" --output text)
job=${job_arn##*/}
aws sagemaker describe-processing-job --processing-job-name "$job" --output json > evidence/monitor-job.json
aws sagemaker list-tags --resource-arn "$job_arn" --output json > evidence/monitor-job-tags.json
echo "evidence written"
