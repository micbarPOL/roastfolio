#!/usr/bin/env bash
set -euo pipefail

environment="${1:?environment required}"
stack="${2:?stack required}"
region="${3:?region required}"

case "$environment" in
  dev) retention_days=7 ;;
  prod) retention_days=30 ;;
  *) echo "Unsupported environment: $environment" >&2; exit 1 ;;
esac

function_names=$(aws cloudformation list-stack-resources \
  --stack-name "$stack" --region "$region" \
  --query "StackResourceSummaries[?ResourceType=='AWS::Lambda::Function' && ResourceStatus!='DELETE_COMPLETE'].PhysicalResourceId" \
  --output text)

if [[ -z "$function_names" || "$function_names" == "None" ]]; then
  echo "No Lambda functions found in stack $stack" >&2
  exit 1
fi

for function_name in $function_names; do
  log_group="/aws/lambda/$function_name"
  existing=$(aws logs describe-log-groups \
    --region "$region" --log-group-name-prefix "$log_group" \
    --query "logGroups[?logGroupName=='$log_group'].logGroupName | [0]" --output text)
  if [[ -z "$existing" || "$existing" == "None" ]]; then
    if ! aws logs create-log-group --region "$region" --log-group-name "$log_group"; then
      existing=$(aws logs describe-log-groups \
        --region "$region" --log-group-name-prefix "$log_group" \
        --query "logGroups[?logGroupName=='$log_group'].logGroupName | [0]" --output text)
      if [[ "$existing" != "$log_group" ]]; then
        echo "Could not create or find log group $log_group" >&2
        exit 1
      fi
    fi
  fi
  aws logs put-retention-policy --region "$region" \
    --log-group-name "$log_group" --retention-in-days "$retention_days"
done