#!/usr/bin/env bash
# What the Topic 5 lab may have left running. Every paid line must end with 0.
# The stack registry stays on purpose (group <prefix>-eta for homework 3; your own MLflow App, if
# the stack made one, is free while idle).
set -u
PREFIX="${TLC_NAME_PREFIX:-tlc}"
# A tuning job name keeps only the first 15 characters of the prefix (steps/tune.py, tune_base_name),
# and its trials are named after it; a longer prefix is matched by those 15 characters.
JOBS="$PREFIX-"
[ "${#PREFIX}" -le 15 ] || JOBS="${PREFIX:0:15}"
echo "prefix: $PREFIX (from TLC_NAME_PREFIX; make sets it from registry/terraform.tfvars), jobs: $JOBS"
# number of names in an AWS CLI text output; empty and "None" are 0
count() { printf '%s' "$1" | tr '\t' '\n' | grep -v -x -e '' -e 'None' | wc -l | tr -d ' '; }
for status in InProgress Stopping; do
  n=$(aws sagemaker list-hyper-parameter-tuning-jobs --status-equals "$status" --name-contains "$JOBS" --query 'HyperParameterTuningJobSummaries[].HyperParameterTuningJobName' --output text)
  echo "tuning jobs $status: $(count "$n")"
  n=$(aws sagemaker list-training-jobs --status-equals "$status" --name-contains "$JOBS" --query 'TrainingJobSummaries[].TrainingJobName' --output text)
  echo "training jobs $status: $(count "$n")"
  n=$(aws sagemaker list-processing-jobs --status-equals "$status" --name-contains "$PREFIX-" --query 'ProcessingJobSummaries[].ProcessingJobName' --output text)
  echo "processing jobs $status: $(count "$n")"
done
n=$(aws sagemaker list-mlflow-tracking-servers --query 'TrackingServerSummaries[].TrackingServerName' --output text)
echo "MLflow tracking servers (paid per hour, must be 0): $(count "$n")"
n=$(aws sagemaker list-endpoints --name-contains "$PREFIX-" --query 'Endpoints[].EndpointName' --output text)
echo "endpoints (none before Topic 6; its serverless $PREFIX-eta then stays until the end of homework 4): $(count "$n")"
n=$(aws sagemaker list-mlflow-apps --query "Summaries[?contains(Name, '$PREFIX-')].Name" --output text 2>/dev/null)
echo "your own MLflow apps (free while idle, kept; the shared App of the course account is not counted): $(count "$n")"
