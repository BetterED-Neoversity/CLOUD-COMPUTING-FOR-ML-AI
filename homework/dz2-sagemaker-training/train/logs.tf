# The two Logs Insights queries of homework 2, saved in the account so that the console and
# `make evidence` run the same text. The field names of the validator query follow the JSON log
# of Topic 3 (decision, reason, receive_count); `make evidence` adds the job duration from DescribeTrainingJob.

resource "aws_cloudwatch_query_definition" "validator_rejections" {
  name            = local.name["hw2-validator-rejections"]
  log_group_names = [local.validator_log_group]
  query_string    = <<-EOT
    fields @timestamp, decision, reason, receive_count
    | filter ispresent(decision)
    | stats count(*) as records, max(receive_count) as max_receive_count by decision, reason
    | sort records desc
  EOT
}

resource "aws_cloudwatch_query_definition" "job_errors_duration" {
  name            = local.name["hw2-job-errors-duration"]
  log_group_names = [for g in data.aws_cloudwatch_log_group.jobs : g.name]
  query_string    = <<-EOT
    fields @timestamp, @logStream, @message
    | parse @logStream "*/*" as job, host
    | stats min(@timestamp) as first_event, max(@timestamp) as last_event, count(*) as lines,
            sum(strcontains(@message, "Traceback")) as tracebacks,
            sum(strcontains(@message, "Error")) as error_lines by job
    | sort first_event desc
  EOT
}

locals {
  # the validator function of Topic 3 (stack ingest), named name("validator")
  validator_log_group = "/aws/lambda/${local.name["validator"]}"
}
