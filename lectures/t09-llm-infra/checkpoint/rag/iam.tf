# Roles of the stack. Every role gets the permissions boundary of the course account when
# one is given (null in your own account). Policies are inline and name exact ARNs: no
# "Resource": "*" except where an action has no resource (none here).

# ---------------------------------------------------------------- knowledge base service role

resource "aws_iam_role" "kb" {
  name                 = "${var.name_prefix}-bedrock-kb"
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "bedrock.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = local.account_id }
        ArnLike      = { "aws:SourceArn" = "arn:aws:bedrock:${var.region}:${local.account_id}:knowledge-base/*" }
      }
    }]
  })
}

resource "aws_iam_role_policy" "kb" {
  name = "${var.name_prefix}-bedrock-kb-access"
  role = aws_iam_role.kb.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "EmbedWithOneModel"
        Effect   = "Allow"
        Action   = "bedrock:InvokeModel"
        Resource = local.embedding_model_arn
      },
      {
        Sid       = "ListOnlyDocs"
        Effect    = "Allow"
        Action    = "s3:ListBucket"
        Resource  = local.data_bucket_arn
        Condition = { StringLike = { "s3:prefix" = ["${var.docs_prefix}*"] } }
      },
      {
        Sid      = "ReadOnlyDocs"
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = "${local.data_bucket_arn}/${var.docs_prefix}*"
      },
      {
        # s3vectors is a namespace of its own: s3:* would not cover it.
        Sid    = "OwnIndexOnly"
        Effect = "Allow"
        Action = [
          "s3vectors:PutVectors",
          "s3vectors:GetVectors",
          "s3vectors:DeleteVectors",
          "s3vectors:QueryVectors",
          "s3vectors:GetIndex",
        ]
        Resource = aws_s3vectors_index.docs.index_arn
      },
    ]
  })
}

# ---------------------------------------------------------------- RAG API function

resource "aws_iam_role" "api" {
  name                 = "${var.name_prefix}-lambda-rag"
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy   = local.lambda_trust
}

resource "aws_iam_role_policy" "api" {
  name = "${var.name_prefix}-lambda-rag-access"
  role = aws_iam_role.api.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "RetrieveFromOwnKnowledgeBase"
        Effect   = "Allow"
        Action   = "bedrock:Retrieve"
        Resource = aws_bedrockagent_knowledge_base.rag.arn
      },
      # >>> TODO(2): two statements: InvokeModel and InvokeModelWithResponseStream on the profile; the same actions on local.llm_model_arns, only when bedrock:InferenceProfileArn equals the profile.
      {
        Sid      = "InvokeThroughTheProfile"
        Effect   = "Allow"
        Action   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
        Resource = aws_bedrock_inference_profile.llm.arn
      },
      {
        Sid       = "ModelsOnlyViaTheProfile"
        Effect    = "Allow"
        Action    = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
        Resource  = local.llm_model_arns
        Condition = { StringEquals = { "bedrock:InferenceProfileArn" = aws_bedrock_inference_profile.llm.arn } }
      },
      # <<< TODO
      {
        Sid      = "OwnLogGroup"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.api.arn}:*"
      },
      {
        # The guardrail of Topic 10: one parameter, written by the stack govern.
        Sid      = "ReadGuardrailParameter"
        Effect   = "Allow"
        Action   = "ssm:GetParameter"
        Resource = "arn:aws:ssm:${var.region}:${local.account_id}:parameter${local.guardrail_param}"
      },
      {
        # A Converse call with guardrailConfig is also authorized as ApplyGuardrail: on the
        # guardrail (its id is unknown until Topic 10 creates it, so the guardrails of this
        # account) and, for the Standard tier, on the guardrail profile in every destination Region.
        Sid    = "ApplyTheCourseGuardrail"
        Effect = "Allow"
        Action = "bedrock:ApplyGuardrail"
        Resource = concat(
          ["arn:aws:bedrock:${var.region}:${local.account_id}:guardrail/*"],
          [for r in var.guardrail_profile_regions : "arn:aws:bedrock:${r}:${local.account_id}:guardrail-profile/us.guardrail.v1:0"],
        )
      },
    ]
  })
}

# ---------------------------------------------------------------- sync function

resource "aws_iam_role" "sync" {
  name                 = "${var.name_prefix}-lambda-rag-sync"
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy   = local.lambda_trust
}

resource "aws_iam_role_policy" "sync" {
  name = "${var.name_prefix}-lambda-rag-sync-access"
  role = aws_iam_role.sync.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "SyncOwnKnowledgeBase"
        Effect   = "Allow"
        Action   = ["bedrock:StartIngestionJob", "bedrock:ListIngestionJobs"]
        Resource = aws_bedrockagent_knowledge_base.rag.arn
      },
      {
        Sid      = "ReadOwnQueue"
        Effect   = "Allow"
        Action   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
        Resource = aws_sqs_queue.sync.arn
      },
      {
        Sid      = "OwnLogGroup"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.sync.arn}:*"
      },
    ]
  })
}

locals {
  lambda_trust = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}
