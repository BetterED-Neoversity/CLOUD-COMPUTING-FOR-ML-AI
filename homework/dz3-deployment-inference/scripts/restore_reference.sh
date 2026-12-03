#!/usr/bin/env bash
# What a student without Topic 5 (or without a complete homework 2) takes from the course's reference set.
# Source: s3://tlc-platform-mlflow-<account>/reference/t05 of the course account (CHECKPOINT_URI overrides it),
# which every student may read. Run by make start after the stack registry is up: the bucket names come from
# its outputs. Safe to repeat.
#   scripts/restore_reference.sh          the candidate: models/candidate-reference/ into your models bucket,
#                                         the jobs.json of the set to evidence/reference_jobs.json
#   HW2=1 scripts/restore_reference.sh    also the reference homework 2 run: features into your data bucket,
#                                         models/run2-reference/ into your models bucket, evidence/hw2_jobs.json
# The jobs.json of the set names the buckets s3://REFERENCE_DATA/ and s3://REFERENCE_MODELS/: yours replace them.
set -euo pipefail
cd "$(dirname "$0")/.."
SRC="${CHECKPOINT_URI:-}"
if [ -z "$SRC" ]; then
  SRC="s3://tlc-platform-mlflow-$(aws sts get-caller-identity --query Account --output text)/reference/t05"
fi
if ! aws s3 ls "$SRC/evidence/jobs.json" >/dev/null 2>&1; then
  echo "no reference set at $SRC: ask the teacher, the course team builds it" >&2
  exit 1
fi
DATA="$(terraform -chdir=registry output -raw data_bucket)"
MODELS="$(terraform -chdir=registry output -raw models_bucket)"
mkdir -p evidence
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
aws s3 cp "$SRC/evidence/jobs.json" "$tmp" --only-show-errors
sed -e "s#s3://REFERENCE_DATA/#s3://$DATA/#g" -e "s#s3://REFERENCE_MODELS/#s3://$MODELS/#g" "$tmp" > evidence/reference_jobs.json
python3 -c "import json,sys; json.load(open(sys.argv[1]))" evidence/reference_jobs.json
aws s3 sync "$SRC/models/candidate-reference/" "s3://$MODELS/candidate-reference/" --only-show-errors
echo "reference candidate: s3://$MODELS/candidate-reference/"
if [ -n "${HW2:-}" ]; then
  aws s3 sync "$SRC/data/features/" "s3://$DATA/features/" --only-show-errors
  aws s3 sync "$SRC/models/run2-reference/" "s3://$MODELS/run2-reference/" --only-show-errors
  cp evidence/reference_jobs.json evidence/hw2_jobs.json
  echo "reference homework 2: features in s3://$DATA/features/, run2-reference in s3://$MODELS/, evidence/hw2_jobs.json"
fi
