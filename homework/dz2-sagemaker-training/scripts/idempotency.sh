#!/usr/bin/env bash
# Idempotency test of the ingest pipeline (homework 2, basic level).
# The same raw file arrives twice: there must be one validated object version, one monthly
# manifest and the decision «duplicate» in the validator's log: its conditional write got
# 412 Precondition Failed. Writes evidence/idempotency.txt.
set -eu
: "${DATA_BUCKET:?set DATA_BUCKET (make env prints it)}"
# January 2025: after step 2 the function applies contract v2, and a v1 month (October-December)
# arriving again goes to quarantine/ instead of «duplicate».
MONTH="${MONTH:-2025-01}"
PREFIX="${TLC_NAME_PREFIX:-tlc}"
RAW="raw/green_tripdata_${MONTH}.parquet"
MANIFEST="validated/manifests/green/${MONTH}.json"
YEAR="${MONTH%-*}"; MON="${MONTH#*-}"   # month=01: the zero-padded partition of the validator
VALIDATED="validated/green/year=${YEAR}/month=${MON}/"
START=$(($(date +%s) * 1000))
for i in 1 2; do
  aws s3api copy-object --bucket "$DATA_BUCKET" --key "$RAW" --copy-source "$DATA_BUCKET/$RAW" \
    --metadata-directive REPLACE --metadata "delivery=idempotency-$i" --query VersionId --output text
done
echo "waiting 120 s for both deliveries to pass the queue"
sleep 120
{
  echo "object versions under $VALIDATED:"
  aws s3api list-object-versions --bucket "$DATA_BUCKET" --prefix "$VALIDATED" --query 'length(Versions)'
  echo "manifest versions of $MANIFEST:"
  aws s3api list-object-versions --bucket "$DATA_BUCKET" --prefix "$MANIFEST" --query 'length(Versions)'
  echo "decisions of the validator since the test started (duplicate twice; quarantined means a month of another contract):"
  aws logs filter-log-events --log-group-name "/aws/lambda/$PREFIX-validator" --start-time "$START" \
    --filter-pattern '{ $.decision = "duplicate" || $.decision = "validated" || $.decision = "quarantined" }' --query 'events[].message' --output text
} | tee evidence/idempotency.txt
