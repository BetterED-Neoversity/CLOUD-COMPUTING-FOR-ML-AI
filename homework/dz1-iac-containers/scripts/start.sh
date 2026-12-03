#!/usr/bin/env bash
# make start: create or verify what the practicum of Topic 1 leaves behind, so that homework 1 needs
# nothing from the lectures. Safe to repeat. Whatever exists is left as it is, whoever made it:
#   data bucket tlc-data-<owner>-<number> (versioning, Block Public Access, lifecycle rule, tags),
#   raw/ with the two Green taxi files and reports/ with the baseline report,
#   role <prefix>-reader with its inline policy, instance profile <prefix>-reader (no tags, as in Topic 1),
#   log group /<prefix>/profile (7 days) with the log lines of the profiler (written again when the
#   group has no event of the last 6 days).
# These are the nine resources that core/imports.tf adopts. No instance is started: the baseline report
# and the log lines come from a local run of start/profile_data.py on the same files.
#
#   OWNER=<nick> [NAME_PREFIX=...] [BOUNDARY_ARN=...] scripts/start.sh      (make start OWNER=<nick>)
#
# Prefix and boundary follow make tfvars: in the course account (a role tlc-platform-...) the boundary
# comes from scripts/platform_value.sh and the prefix is tlc-<owner>; in your own account both are
# empty and the prefix is tlc.
set -euo pipefail
cd "$(dirname "$0")/.."

OWNER=${OWNER:-}
PYTHON=${PYTHON:-../../.venv/bin/python}
PLATFORM_VALUE=${PLATFORM_VALUE:-../../scripts/platform_value.sh}
export AWS_REGION=${AWS_REGION:-us-east-1}
# many students create IAM and S3 resources at the same minute: retry throttled calls instead of failing
export AWS_RETRY_MODE=adaptive AWS_MAX_ATTEMPTS=10

TRIPS=green_tripdata_2024-12.parquet
ZONES=taxi_zone_lookup.csv
TRIPS_BYTES=1312306
ZONES_BYTES=12331
REPORT_KEY=reports/profile-green-2024-12.md
TLC_URL=https://d37ci6vzurychx.cloudfront.net

die() { echo "start: $*" >&2; exit 1; }
exists() { echo "exists:  $1"; }
created() { echo "created: $1"; }

# need <command...>: 0 when the command succeeds, 1 when AWS says the thing is not there, else stop
OUT=
need() {
  if OUT=$("$@" 2>&1); then return 0; fi
  if grep -qE 'NoSuch|NotFound|Not Found|\(404\)|ResourceNotFoundException|does not exist' <<<"$OUT"; then return 1; fi
  die "$1 ${2:-} ${3:-}: $OUT"
}

# --- 0. guards ---------------------------------------------------------------------------------------
[[ $OWNER =~ ^[a-z0-9]+$ ]] || die "set your nick (lowercase letters and digits): make start OWNER=<nick>"
[ "$AWS_REGION" = us-east-1 ] || die "AWS_REGION is $AWS_REGION; the course works in us-east-1 only"
for f in start/lifecycle.json start/profile_data.py core/policies/tlc-reader-trust.json core/policies/tlc-reader-permissions.json.tftpl; do
  [ -f "$f" ] || die "$f is missing: run this from the homework folder"
done
"$PYTHON" -c "import duckdb" 2>/dev/null || die "$PYTHON has no duckdb: run make setup in the root of the repository"
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text) || die "no AWS session: sign in and export AWS_PROFILE first"

BOUNDARY_ARN=${BOUNDARY_ARN:-}
[ -n "$BOUNDARY_ARN" ] || BOUNDARY_ARN=$("$PLATFORM_VALUE" boundary)
if [ -n "$BOUNDARY_ARN" ]; then
  P=${NAME_PREFIX:-tlc-$OWNER}
else
  P=tlc
  [ -z "${NAME_PREFIX:-}" ] || [ "$NAME_PREFIX" = tlc ] || die "in your own account the prefix is tlc, not $NAME_PREFIX"
fi
ROLE=$P-reader
LOG_GROUP=/$P/profile
echo "start: owner $OWNER, prefix $P, account ${ACCOUNT_ID//[0-9]/*}, boundary $([ -n "$BOUNDARY_ARN" ] && echo set || echo none)"

# --- 1-2. bucket and its settings ----------------------------------------------------------------------
names=$(aws s3api list-buckets --query 'Buckets[].Name' --output text | tr '\t' '\n' | grep -E "^tlc-data-${OWNER}-[0-9]+\$" || true)
found=$(printf '%s' "$names" | grep -c . || true)
BUCKET=
if [ "$found" -gt 1 ]; then
  die "more than one bucket tlc-data-$OWNER-<number>: $(echo $names). Tell the mentor which one is yours"
elif [ "$found" -eq 1 ]; then
  BUCKET=$names
  exists "bucket $BUCKET"
else
  for _ in 1 2 3 4 5; do
    candidate=tlc-data-$OWNER-$RANDOM
    if OUT=$(aws s3api create-bucket --bucket "$candidate" 2>&1); then BUCKET=$candidate; break; fi
    grep -q BucketAlreadyExists <<<"$OUT" || die "create-bucket $candidate: $OUT"
  done
  [ -n "$BUCKET" ] || die "no free bucket name after 5 tries: run make start again"
  aws s3api wait bucket-exists --bucket "$BUCKET"
  created "bucket $BUCKET"
fi

if [ "$(aws s3api get-bucket-versioning --bucket "$BUCKET" --query Status --output text)" = Enabled ]; then
  exists "versioning"
else
  aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
  created "versioning"
fi
if need aws s3api get-public-access-block --bucket "$BUCKET" \
    && [ "$(aws s3api get-public-access-block --bucket "$BUCKET" --output text --query \
      'PublicAccessBlockConfiguration | BlockPublicAcls && IgnorePublicAcls && BlockPublicPolicy && RestrictPublicBuckets')" = True ]; then
  exists "Block Public Access"
else
  aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
  created "Block Public Access"
fi
if need aws s3api get-bucket-lifecycle-configuration --bucket "$BUCKET"; then
  exists "lifecycle rule"
else
  aws s3api put-bucket-lifecycle-configuration --bucket "$BUCKET" --lifecycle-configuration file://start/lifecycle.json
  created "lifecycle rule"
fi
if need aws s3api get-bucket-tagging --bucket "$BUCKET"; then
  exists "bucket tags"
else
  aws s3api put-bucket-tagging --bucket "$BUCKET" --tagging \
    "TagSet=[{Key=course,Value=cloud-ml},{Key=component,Value=data},{Key=owner,Value=$OWNER}]"
  created "bucket tags"
fi

# --- 3-4. the two data files: local copy, then raw/ in the bucket ------------------------------------------
mkdir -p data
fetch() { # file url expected-bytes
  if [ -s "data/$1" ]; then
    exists "data/$1"
  elif need aws s3api head-object --bucket "$BUCKET" --key "raw/$1"; then
    aws s3 cp "s3://$BUCKET/raw/$1" "data/$1" --only-show-errors
    created "data/$1 (from the bucket)"
  else
    curl -sSL --fail --retry 3 -o "data/$1" "$2"
    created "data/$1 (from the TLC site)"
  fi
  size=$(wc -c < "data/$1" | tr -d ' ')
  [ "$size" = "$3" ] || echo "warning: data/$1 is $size bytes, Topic 1 used $3; the profile may differ from the course text"
}
fetch "$TRIPS" "$TLC_URL/trip-data/$TRIPS" "$TRIPS_BYTES"
fetch "$ZONES" "$TLC_URL/misc/$ZONES" "$ZONES_BYTES"
for f in "$TRIPS" "$ZONES"; do
  if need aws s3api head-object --bucket "$BUCKET" --key "raw/$f"; then
    exists "raw/$f"
  else
    aws s3 cp "data/$f" "s3://$BUCKET/raw/" --only-show-errors
    created "raw/$f"
  fi
done

# --- 5. log group ---------------------------------------------------------------------------------------------
group=$(aws logs describe-log-groups --log-group-name-prefix "$LOG_GROUP" \
  --query "logGroups[?logGroupName=='$LOG_GROUP'].logGroupName | [0]" --output text)
if [ "$group" = None ]; then
  aws logs create-log-group --log-group-name "$LOG_GROUP" --tags "course=cloud-ml,component=observability,owner=$OWNER"
  created "log group $LOG_GROUP"
else
  exists "log group $LOG_GROUP"
fi
retention=$(aws logs describe-log-groups --log-group-name-prefix "$LOG_GROUP" \
  --query "logGroups[?logGroupName=='$LOG_GROUP'].retentionInDays | [0]" --output text)
if [ "$retention" = None ]; then
  aws logs put-retention-policy --log-group-name "$LOG_GROUP" --retention-in-days 7
  created "retention 7 days"
fi

# --- 6-8. role, its policy, instance profile -------------------------------------------------------------------
if need aws iam get-role --role-name "$ROLE"; then
  exists "role $ROLE"
else
  aws iam create-role --role-name "$ROLE" \
    --assume-role-policy-document file://core/policies/tlc-reader-trust.json \
    --tags "Key=course,Value=cloud-ml" "Key=component,Value=access" "Key=owner,Value=$OWNER" \
    ${BOUNDARY_ARN:+--permissions-boundary "$BOUNDARY_ARN"} > /dev/null
  aws iam wait role-exists --role-name "$ROLE"
  created "role $ROLE"
fi
if need aws iam get-role-policy --role-name "$ROLE" --policy-name "$ROLE-access"; then
  exists "role policy $ROLE-access"
else
  policy=$(mktemp)
  trap 'rm -f "$policy"' EXIT
  # the same file that Terraform renders with templatefile, so make plan finds nothing to change in it
  sed -e "s|\${bucket}|$BUCKET|g" -e "s|\${account_id}|$ACCOUNT_ID|g" -e "s|\${log_group}|$LOG_GROUP|g" \
    core/policies/tlc-reader-permissions.json.tftpl > "$policy"
  ! grep -q '\${' "$policy" || die "the policy template has a placeholder that start.sh does not fill"
  aws iam put-role-policy --role-name "$ROLE" --policy-name "$ROLE-access" --policy-document "file://$policy"
  created "role policy $ROLE-access"
fi
# no tags on the profile: that is how Topic 1 made it, and the text of the homework relies on it
if need aws iam get-instance-profile --instance-profile-name "$ROLE"; then
  exists "instance profile $ROLE"
else
  aws iam create-instance-profile --instance-profile-name "$ROLE" > /dev/null
  aws iam wait instance-profile-exists --instance-profile-name "$ROLE"
  created "instance profile $ROLE"
fi
if [ -z "$(aws iam get-instance-profile --instance-profile-name "$ROLE" --query 'InstanceProfile.Roles[].RoleName' --output text)" ]; then
  aws iam add-role-to-instance-profile --instance-profile-name "$ROLE" --role-name "$ROLE"
  created "role $ROLE in the instance profile"
fi

# --- 9-10. baseline report and log lines: one local run of the profiler of Topic 1 ---------------------------
LINES=data/.start-profile.jsonl
profile_locally() {
  "$PYTHON" start/profile_data.py --trips "data/$TRIPS" --zones "data/$ZONES" --out data/report-t1.md > "$LINES"
}
if need aws s3api head-object --bucket "$BUCKET" --key "$REPORT_KEY"; then
  exists "$REPORT_KEY"
else
  profile_locally
  aws s3 cp data/report-t1.md "s3://$BUCKET/$REPORT_KEY" --only-show-errors
  date -u +%FT%TZ | aws s3 cp - "s3://$BUCKET/reports/_SUCCESS" --only-show-errors
  created "$REPORT_KEY (profiler run on this computer)"
fi
# 6 days, not 7: the group keeps events for 7 days, and lines about to expire would not last until step 9
last=$(aws logs describe-log-streams --log-group-name "$LOG_GROUP" --order-by LastEventTime --descending --limit 1 \
  --query 'logStreams[0].lastEventTimestamp' --output text)
if [ "$last" != None ] && [ "$last" -gt $(( ($(date +%s) - 6 * 86400) * 1000 )) ]; then
  exists "log lines in $LOG_GROUP"
else
  [ -s "$LINES" ] || profile_locally
  events=$(mktemp)
  "$PYTHON" - "$LINES" "$events" <<'PY'
import json, sys, time
now = int(time.time() * 1000)
lines = [l for l in open(sys.argv[1], encoding="utf-8").read().splitlines() if l.strip()]
json.dump([{"timestamp": now + i, "message": l} for i, l in enumerate(lines)], open(sys.argv[2], "w"))
PY
  aws logs create-log-stream --log-group-name "$LOG_GROUP" --log-stream-name start-local
  aws logs put-log-events --log-group-name "$LOG_GROUP" --log-stream-name start-local \
    --log-events "file://$events" --query rejectedLogEventsInfo --output text > /dev/null
  rm -f "$events"
  created "log lines in $LOG_GROUP (the same profiler run)"
fi

# --- 11. verify with the checks of the homework -------------------------------------------------------------
bad=0
check() { # label, then the command that must succeed
  local label=$1; shift
  if OUT=$("$@" 2>&1); then echo "ok:      $label"; else echo "FAILED:  $label: $OUT"; bad=1; fi
}
check "bucket versioning is Enabled" test "$(aws s3api get-bucket-versioning --bucket "$BUCKET" --query Status --output text)" = Enabled
check "raw/$TRIPS" aws s3api head-object --bucket "$BUCKET" --key "raw/$TRIPS"
check "raw/$ZONES" aws s3api head-object --bucket "$BUCKET" --key "raw/$ZONES"
check "$REPORT_KEY" aws s3api head-object --bucket "$BUCKET" --key "$REPORT_KEY"
check "role $ROLE" aws iam get-role --role-name "$ROLE" --query Role.RoleName --output text
check "role policy $ROLE-access" aws iam get-role-policy --role-name "$ROLE" --policy-name "$ROLE-access" --query PolicyName --output text
check "instance profile $ROLE" aws iam get-instance-profile --instance-profile-name "$ROLE" --query InstanceProfile.InstanceProfileName --output text
check "log group $LOG_GROUP" test "$(aws logs describe-log-groups --log-group-name-prefix "$LOG_GROUP" --query "logGroups[?logGroupName=='$LOG_GROUP'] | length(@)" --output text)" = 1
[ "$bad" = 0 ] || die "a check failed: run make start again; if it fails again, send this output to the mentor"
echo
echo "export DATA_BUCKET=$BUCKET"
