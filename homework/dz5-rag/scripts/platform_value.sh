#!/usr/bin/env bash
# A value of the course platform (named tlc-platform) for make tfvars, read from who you are:
#   scripts/platform_value.sh boundary   the permissions boundary every role of yours must carry
#   scripts/platform_value.sh trail      the platform's management-events trail
#   scripts/platform_value.sh trail-logs where the platform's trails write (Topic 10)
#   scripts/platform_value.sh analyzer   the platform's external access analyzer (Topic 10)
#   scripts/platform_value.sh cdn-bucket the shared CDN bucket of homework 3, bonus B (write under <owner>/)
#   scripts/platform_value.sh cdn         the domain of the shared CloudFront distribution in front of it
# Prints the value when you work as a role of the platform (assumed-role/tlc-platform-…, sign-in of the
# course account) and an empty line in your own account. Without a session it stops with status 1,
# so that make tfvars never writes the own-account settings by mistake.
set -euo pipefail
WHAT=${1:-}
case "$WHAT" in boundary | trail | trail-logs | analyzer | cdn | cdn-bucket) ;; *) echo "usage: $0 boundary|trail|trail-logs|analyzer|cdn|cdn-bucket" >&2; exit 2 ;; esac
ME=$(aws sts get-caller-identity --query Arn --output text) \
  || { echo "No AWS session: sign in and export AWS_PROFILE first (Topic 1, practicum, step 0)." >&2; exit 1; }
case "$ME" in
  arn:aws:sts::*:assumed-role/tlc-platform-*) ;;
  *) echo; exit 0 ;;
esac
ACCOUNT=$(cut -d: -f5 <<<"$ME")
case "$WHAT" in
  boundary) echo "arn:aws:iam::$ACCOUNT:policy/tlc-platform-student-boundary" ;;
  trail) echo "arn:aws:cloudtrail:us-east-1:$ACCOUNT:trail/tlc-platform-management" ;;
  trail-logs) echo "s3://tlc-platform-logs-$ACCOUNT/cloudtrail/AWSLogs/$ACCOUNT/CloudTrail" ;;
  analyzer) echo "arn:aws:access-analyzer:us-east-1:$ACCOUNT:analyzer/tlc-platform-external-access" ;;
  cdn-bucket) echo "tlc-platform-cdn-$ACCOUNT" ;;
  cdn)
    DOMAIN=$(aws cloudfront list-distributions --query "DistributionList.Items[?Comment=='tlc-platform-cdn-$ACCOUNT'].DomainName | [0]" --output text) \
      || { echo "Cannot read the shared CDN: ask the teacher." >&2; exit 1; }
    if [ -z "$DOMAIN" ] || [ "$DOMAIN" = "None" ]; then echo "The shared CDN of the course is not there yet: ask the teacher." >&2; exit 1; fi
    echo "$DOMAIN" ;;
esac
