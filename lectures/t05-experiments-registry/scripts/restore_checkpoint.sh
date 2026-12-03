#!/usr/bin/env bash
# Checkpoint of Topic 5 for a student whose homework 2 failed: the reference homework 2 state
# copied into your own buckets — features (data bucket), the run run2-reference with
# model.tar.gz and evaluation.json (models bucket) — and Topic 4's evidence/jobs.json that
# points at them. Source: the course's reference set; in the course account it
# is s3://tlc-platform-mlflow-<account>/reference/t05, CHECKPOINT_URI overrides it.
# Run it after make up: the bucket names come from the outputs of the stack registry.
set -euo pipefail
SRC="${CHECKPOINT_URI:-}"
if [ -z "$SRC" ]; then
  SRC="s3://tlc-platform-mlflow-$(aws sts get-caller-identity --query Account --output text)/reference/t05"
fi
if ! aws s3 ls "$SRC/evidence/jobs.json" >/dev/null 2>&1; then
  echo "no reference set at $SRC: ask the teacher" >&2
  exit 1
fi
DATA="$(terraform -chdir=registry output -raw data_bucket)"
MODELS="$(terraform -chdir=registry output -raw models_bucket)"
JOBS=../../homework/dz2-sagemaker-training/evidence/jobs.json
aws s3 sync "$SRC/data/features/" "s3://$DATA/features/"
aws s3 sync "$SRC/models/run2-reference/" "s3://$MODELS/run2-reference/"
mkdir -p "$(dirname "$JOBS")"
if [ -s "$JOBS" ]; then cp "$JOBS" "$JOBS.before-checkpoint"; echo "your jobs.json is kept as $JOBS.before-checkpoint"; fi
tmp="$(mktemp)"
aws s3 cp "$SRC/evidence/jobs.json" "$tmp"
sed -e "s#s3://REFERENCE_DATA/#s3://$DATA/#g" -e "s#s3://REFERENCE_MODELS/#s3://$MODELS/#g" "$tmp" > "$JOBS"
rm -f "$tmp"
python3 -c "import json,sys; json.load(open(sys.argv[1]))" "$JOBS"
echo "restored: features in s3://$DATA/features/, run2-reference in s3://$MODELS/, $JOBS"
