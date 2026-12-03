#!/usr/bin/env bash
# CLI profiles of the course account (sign-in option A): your IAM user tlc-platform-user-<nick> may only
# take your role tlc-platform-student-<nick>. Run after `aws login --profile course-login`:
#   make aws-profile OWNER=<nick> [LOGIN=course-login] [PROFILE=course]
# Writes two profiles into the AWS CLI config (~/.aws/config, or $AWS_CONFIG_FILE):
#   <PROFILE>-role  role_arn of your role, source_profile <LOGIN>, role_session_name <nick>;
#   <PROFILE>       credential_process over <PROFILE>-role. Terraform cannot take a role whose
#                   source_profile is an aws login session; a process profile works for Terraform,
#                   boto3 and the CLI, and takes the role again when its one-hour session ends.
# ACCOUNT=<account id> skips reading the account from the login session (the offline test sets it).
set -euo pipefail
OWNER=${OWNER:-}
LOGIN=${LOGIN:-course-login}
PROFILE=${PROFILE:-course}
[[ $OWNER =~ ^[a-z0-9]+$ ]] || { echo "OWNER is your nick from the teacher, lowercase letters and digits: make aws-profile OWNER=<nick>" >&2; exit 2; }

if [ -z "${ACCOUNT:-}" ]; then
  ME=$(aws sts get-caller-identity --profile "$LOGIN" --query Arn --output text) \
    || { echo "No session for the profile $LOGIN: run aws login --profile $LOGIN first." >&2; exit 1; }
  ACCOUNT=$(cut -d: -f5 <<<"$ME")
  case "$ME" in
    */tlc-platform-user-"$OWNER") ;;
    *) echo "Note: $LOGIN is ${ME##*:}, not the user tlc-platform-user-$OWNER of the course account. In your own account this command is not needed: export AWS_PROFILE=$LOGIN" >&2 ;;
  esac
fi
[[ $ACCOUNT =~ ^[0-9]{12}$ ]] || { echo "Account id must be 12 digits, got: $ACCOUNT" >&2; exit 2; }

ROLE="$PROFILE-role"
aws configure set role_arn "arn:aws:iam::$ACCOUNT:role/tlc-platform-student-$OWNER" --profile "$ROLE"
aws configure set source_profile "$LOGIN" --profile "$ROLE"
aws configure set role_session_name "$OWNER" --profile "$ROLE"
aws configure set region us-east-1 --profile "$ROLE"
aws configure set credential_process "aws configure export-credentials --profile $ROLE --format process" --profile "$PROFILE"
aws configure set region us-east-1 --profile "$PROFILE"
echo "Profiles $ROLE and $PROFILE are written. Next: export AWS_PROFILE=$PROFILE"
