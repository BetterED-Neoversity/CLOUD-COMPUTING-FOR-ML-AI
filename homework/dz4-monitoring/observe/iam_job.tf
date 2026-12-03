# The monitoring and scoring jobs run with the role tlc-sagemaker-job of core (Topic 2), and
# the pipeline eta-monitor runs with the same role: the contract (§3) publishes no pipeline role
# of Topic 7, and the plan names no new one. SageMaker Pipelines names the jobs of a step
# pipelines-<execution>-<step>-<hash> whatever base_job_name says, so the role may create any
# processing job, but only with the tag course = cloud-ml, as the pipeline role of Topic 7 does.
# Core is not edited: this stack attaches one more policy to that role, and its destroy detaches it.

resource "aws_iam_policy" "monitor_job" {
  name        = "${local.p}-eta-monitor-job"
  description = "Monitoring and offline scoring of homework 4: read the prediction log and the labels, write reports, publish into ${local.monitor_namespace}."
  policy = templatefile("${path.module}/policies/monitor-job.json.tftpl", {
    data_bucket = local.data_bucket
    log_prefix  = local.log_prefix
    namespace   = local.monitor_namespace
    region      = var.region
    account_id  = local.account_id
    job_role    = local.core.roles.sagemaker_job
  })
}

resource "aws_iam_role_policy_attachment" "monitor_job" {
  role       = local.job_role_name
  policy_arn = aws_iam_policy.monitor_job.arn
}
