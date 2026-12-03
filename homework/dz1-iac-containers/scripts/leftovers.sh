#!/usr/bin/env bash
# Proof that the lab part of homework 1 left nothing behind. Core, the state bucket
# and one image of each target stay until the end of the final project.
# Every line must say «gone» or «0». Counts cover only your own resources (NAME_PREFIX):
# in the course account the other students' and the platform's are not yours to judge.
set -uo pipefail
PREFIX="${NAME_PREFIX:-tlc}"
ECR_REPOSITORY="${ECR_REPOSITORY:-$PREFIX-prep}"

# «gone» only when Lambda says the function does not exist: a refusal or an expired session is not a proof
if out=$(aws lambda get-function --function-name "$PREFIX-passrole-test" 2>&1 >/dev/null); then
  echo "lambda $PREFIX-passrole-test: EXISTS"
elif grep -q ResourceNotFoundException <<<"$out"; then
  echo "lambda $PREFIX-passrole-test: gone"
else
  echo "lambda $PREFIX-passrole-test: UNKNOWN (${out##*: })"
fi

dev=$(aws ecr list-images --repository-name "$ECR_REPOSITORY" --filter tagStatus=TAGGED \
  --query "length(imageIds[?starts_with(imageTag, 'dev-')])" --output text 2>/dev/null || echo 0)
echo "ecr $ECR_REPOSITORY images with a dev-* tag: $dev"

untagged=$(aws ecr list-images --repository-name "$ECR_REPOSITORY" --filter tagStatus=UNTAGGED \
  --query "length(imageIds)" --output text 2>/dev/null || echo 0)
echo "ecr $ECR_REPOSITORY untagged images: $untagged"

never=0
for group_prefix in "/$PREFIX/" "/aws/lambda/$PREFIX-"; do
  n=$(aws logs describe-log-groups --log-group-name-prefix "$group_prefix" \
    --query "length(logGroups[?!retentionInDays])" --output text)
  never=$((never + n))
done
echo "log groups /$PREFIX/* and /aws/lambda/$PREFIX-* without retention: $never"
