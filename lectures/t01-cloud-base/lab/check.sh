#!/usr/bin/env bash
# Read-only self-check of the state after the Topic 1 practice. It changes nothing.
# Usage: BUCKET=<your bucket> NAME_PREFIX=<your prefix> [BOUNDARY_ARN=<boundary>] ./check.sh
# NAME_PREFIX is tlc-<nick> in the course account and tlc in your own account (the default).
# BOUNDARY_ARN is set in the course account only; then the role must carry that boundary.
set -uo pipefail
: "${BUCKET:?Set BUCKET=<your bucket name>}"
REGION="${AWS_REGION:-us-east-1}"
PREFIX="${NAME_PREFIX:-tlc}"
LOG_GROUP="/$PREFIX/profile"
ROLE="$PREFIX-reader"
INSTANCE_NAME="$PREFIX-profile"
fail=0

check() {  # check "<what>" "<expected>" "<actual>"
  if [ "$2" = "$3" ]; then
    echo "PASS  $1"
  else
    echo "FAIL  $1 (expected: $2, got: ${3:-nothing})"
    fail=1
  fi
}
q() { "$@" 2>/dev/null || true; }

echo "== Bucket $BUCKET"
check "versioning is Enabled" "Enabled" \
  "$(q aws s3api get-bucket-versioning --bucket "$BUCKET" --query Status --output text)"
check "Block Public Access: all four settings are on" "True True True True" \
  "$(q aws s3api get-public-access-block --bucket "$BUCKET" --output text \
      --query 'PublicAccessBlockConfiguration.[BlockPublicAcls,IgnorePublicAcls,BlockPublicPolicy,RestrictPublicBuckets]' | tr '\t' ' ')"
check "a lifecycle rule is enabled" "Enabled" \
  "$(q aws s3api get-bucket-lifecycle-configuration --bucket "$BUCKET" --query 'Rules[0].Status' --output text)"
for key in course component owner; do
  check "bucket has the tag $key" "1" \
    "$(q aws s3api get-bucket-tagging --bucket "$BUCKET" --query "length(TagSet[?Key=='$key'])" --output text)"
done
for key in raw/green_tripdata_2024-12.parquet raw/taxi_zone_lookup.csv reports/profile-green-2024-12.md reports/_SUCCESS; do
  check "object $key exists" "1" \
    "$(q aws s3api list-objects-v2 --bucket "$BUCKET" --prefix "$key" --query 'length(Contents || `[]`)' --output text)"
done
check "there is no reports/_FAILED" "0" \
  "$(q aws s3api list-objects-v2 --bucket "$BUCKET" --prefix reports/_FAILED --query 'length(Contents || `[]`)' --output text)"
check "the denied upload did not land in raw/" "0" \
  "$(q aws s3api list-objects-v2 --bucket "$BUCKET" --prefix raw/should-not-be-here.md --query 'length(Contents || `[]`)' --output text)"

echo "== Role $ROLE"
check "the role exists" "$ROLE" \
  "$(q aws iam get-role --role-name "$ROLE" --query Role.RoleName --output text)"
check "the instance profile contains the role" "$ROLE" \
  "$(q aws iam get-instance-profile --instance-profile-name "$ROLE" --query 'InstanceProfile.Roles[0].RoleName' --output text)"
for key in course component owner; do
  check "role has the tag $key" "1" \
    "$(q aws iam list-role-tags --role-name "$ROLE" --query "length(Tags[?Key=='$key'])" --output text)"
done
if [ -n "${BOUNDARY_ARN:-}" ]; then
  check "the role carries the permissions boundary" "$BOUNDARY_ARN" \
    "$(q aws iam get-role --role-name "$ROLE" --query Role.PermissionsBoundary.PermissionsBoundaryArn --output text)"
fi

echo "== Log group $LOG_GROUP"
retention="$(q aws logs describe-log-groups --region "$REGION" --log-group-name-prefix "$LOG_GROUP" \
  --query "logGroups[?logGroupName=='$LOG_GROUP'].retentionInDays | [0]" --output text)"
# The core of homework 1 takes this group over and sets 14 days; both states are right.
if [ "$retention" = 14 ]; then
  echo "PASS  retention is 14 days: the core of homework 1 manages this group"
else
  check "retention is 7 days" "7" "$retention"
fi
check "the instance wrote at least one log stream" "True" \
  "$(q aws logs describe-log-streams --region "$REGION" --log-group-name "$LOG_GROUP" \
      --query 'length(logStreams) > `0`' --output text)"

echo "== Compute (after cleanup)"
check "no practice instance is pending or running" "0" \
  "$(q aws ec2 describe-instances --region "$REGION" --output text \
      --filters Name=tag:Name,Values="$INSTANCE_NAME" Name=instance-state-name,Values=pending,running \
      --query 'length(Reservations[].Instances[])')"
check "the EBS volume of the instance is gone" "0" \
  "$(q aws ec2 describe-volumes --region "$REGION" --filters Name=tag:Name,Values="$INSTANCE_NAME" \
      --query 'length(Volumes)' --output text)"

if [ "$fail" -eq 0 ]; then echo "All checks passed."; else echo "Some checks failed: see the FAIL lines."; fi
exit "$fail"
