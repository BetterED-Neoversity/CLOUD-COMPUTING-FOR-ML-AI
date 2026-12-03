#!/usr/bin/env bash
# What homework 2 may have left behind. Every line must end with `0` or `gone`;
# core and ingest stay until the end of the final project and are not listed.
set -u
PREFIX="${TLC_NAME_PREFIX:-tlc}"
count() { if [ -z "$1" ] || [ "$1" = None ]; then echo 0; else echo "$1" | wc -w | tr -d ' '; fi; }
for status in InProgress Stopping; do
  n=$(aws sagemaker list-training-jobs --status-equals "$status" --name-contains "$PREFIX-" --query 'TrainingJobSummaries[].TrainingJobName' --output text)
  echo "training jobs $status: $(count "$n")"
  n=$(aws sagemaker list-processing-jobs --status-equals "$status" --name-contains "$PREFIX-" --query 'ProcessingJobSummaries[].ProcessingJobName' --output text)
  echo "processing jobs $status: $(count "$n")"
done
n=$(aws sagemaker list-training-jobs --status-equals InProgress --query 'TrainingJobSummaries[?WarmPoolStatus.Status==`Available`].TrainingJobName' --output text 2>/dev/null)
echo "warm pools available: $(count "$n")"
if terraform -chdir=train state list >/dev/null 2>&1 && [ -n "$(terraform -chdir=train state list 2>/dev/null)" ]; then
  echo "stack train: $(terraform -chdir=train state list | wc -l | tr -d ' ') resources"
else
  echo "stack train: gone"
fi
# the poison file of `make poison` (additional level); make clean-poison removes it
bucket=$(terraform -chdir=ingest output -raw data_bucket 2>/dev/null)
if [ -n "$bucket" ]; then
  n=$(aws s3api list-objects-v2 --bucket "$bucket" --prefix raw/poison/ --query 'Contents[].Key' --output text 2>/dev/null)
  echo "objects in raw/poison/: $(count "$n")"
fi
# the stack adds an inline policy to the core role; the role belongs to core and may be gone already
out=$(aws iam list-role-policies --role-name "$PREFIX-sagemaker-job" --query "PolicyNames[?@=='$PREFIX-sagemaker-job-hw2']" --output text 2>&1)
if [ $? -ne 0 ]; then
  case "$out" in
    *NoSuchEntity*) echo "inline policy $PREFIX-sagemaker-job-hw2 (its role is gone too): gone" ;;
    *) echo "inline policy $PREFIX-sagemaker-job-hw2: UNKNOWN (CHECK: $out)" ;;
  esac
elif [ -z "$out" ] || [ "$out" = None ]; then
  echo "inline policy $PREFIX-sagemaker-job-hw2: gone"
else
  echo "inline policy $PREFIX-sagemaker-job-hw2: EXISTS"
fi
