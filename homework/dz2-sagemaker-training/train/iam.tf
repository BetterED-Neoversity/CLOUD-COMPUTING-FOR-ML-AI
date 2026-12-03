# Access of the SageMaker job role (core, Topic 2) for homework 2. Core is not edited: the stack
# adds its own inline policy to the role. It is an inline role policy, not a managed one: the
# account keeps a limit of customer managed policies, and one per student would use it up.

# TODO(B): aws_iam_role_policy.job_hw2 (name local.name["sagemaker-job-hw2"], role local.job_role_name, policy from policies/job-hw2.json.tftpl): an inline policy of the core role, no separate policy and attachment
