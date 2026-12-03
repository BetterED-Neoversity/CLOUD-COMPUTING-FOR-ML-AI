#!/usr/bin/env bash
# Create the bucket for the Terraform state outside the stack core, so that no
# `terraform destroy` of core can remove it, and write core/backend.hcl.
# default_tags of the provider do not reach this bucket: the tags are set here.
set -euo pipefail

DATA_BUCKET=$(sed -n 's/^data_bucket *= *"\(.*\)"/\1/p' core/terraform.tfvars)
OWNER=$(sed -n 's/^owner *= *"\(.*\)"/\1/p' core/terraform.tfvars)
: "${DATA_BUCKET:?run make tfvars first}"
: "${OWNER:?run make tfvars first}"
REGION="${AWS_REGION:-us-east-1}"
STATE_BUCKET="tlc-tfstate-${DATA_BUCKET#tlc-data-}"

if aws s3api head-bucket --bucket "$STATE_BUCKET" 2>/dev/null; then
  echo "state bucket exists: $STATE_BUCKET"
else
  aws s3api create-bucket --bucket "$STATE_BUCKET" --region "$REGION"
fi
aws s3api put-bucket-versioning --bucket "$STATE_BUCKET" --versioning-configuration Status=Enabled
aws s3api put-bucket-encryption --bucket "$STATE_BUCKET" --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws s3api put-public-access-block --bucket "$STATE_BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-tagging --bucket "$STATE_BUCKET" --tagging \
  "TagSet=[{Key=course,Value=cloud-ml},{Key=component,Value=state},{Key=owner,Value=$OWNER}]"

cat > core/backend.hcl <<HCL
bucket       = "$STATE_BUCKET"
key          = "core/terraform.tfstate"
region       = "$REGION"
encrypt      = true
use_lockfile = true
HCL
echo "written: core/backend.hcl (state bucket $STATE_BUCKET)"
