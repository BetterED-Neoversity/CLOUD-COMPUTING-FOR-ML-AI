# Execution role of the SageMaker AI Processing and Training jobs of Topics 4-7.
# The condition aws:SourceAccount in the trust policy lets only SageMaker AI acting
# for this account assume the role.

# TODO(B): aws_iam_role.sagemaker_job and aws_iam_role_policy.sagemaker_job (policies/sagemaker-job-trust.json.tftpl and sagemaker-job-permissions.json.tftpl), role "${local.p}-sagemaker-job" with permissions_boundary = var.permissions_boundary_arn: trust sagemaker.amazonaws.com with aws:SourceAccount; read data/curated/ and data/features/, write data/features/ and the bucket models, pull from ECR, write job logs.
