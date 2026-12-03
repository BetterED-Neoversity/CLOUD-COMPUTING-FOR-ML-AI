# The RAG service: Lambda behind a Function URL with AWS_IAM (the pattern of Topic 6).
# Retrieve from the knowledge base, then ConverseStream through the inference profile.

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${local.api_function}"
  retention_in_days = var.log_retention_days
  tags = {
    component = "observability"
  }
}

resource "aws_lambda_function" "api" {
  function_name = local.api_function
  role          = aws_iam_role.api.arn
  package_type  = "Image"
  image_uri     = var.lambda_image_uri
  architectures = ["x86_64"]
  timeout       = var.api_timeout_s
  memory_size   = var.api_memory_mb

  image_config {
    command = ["tlc_prep.rag_api.handler"]
  }

  environment {
    variables = {
      KB_ID                    = aws_bedrockagent_knowledge_base.rag.id
      MODEL_ARN                = aws_bedrock_inference_profile.llm.arn
      MAX_TOKENS               = tostring(var.max_tokens)
      TOP_K                    = tostring(var.top_k)
      PRICE_INPUT_PER_1K       = tostring(var.price_input_per_1k)
      PRICE_OUTPUT_PER_1K      = tostring(var.price_output_per_1k)
      PRICE_QUERY_EMBED_PER_1K = tostring(var.price_query_embedding_per_1k)
      PRICE_VECTOR_QUERY       = tostring(var.price_vector_query)
      METRIC_NAMESPACE         = local.metric_ns
      GUARDRAIL_PARAM          = local.guardrail_param
    }
  }

  logging_config {
    log_format = "JSON"
    log_group  = aws_cloudwatch_log_group.api.name
  }
}

resource "aws_lambda_function_url" "api" {
  function_name      = aws_lambda_function.api.function_name
  authorization_type = "AWS_IAM"
  # The function collects the streamed answer and returns it whole.
  invoke_mode = "BUFFERED"
}
