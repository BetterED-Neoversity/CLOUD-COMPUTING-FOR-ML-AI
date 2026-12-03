# Application inference profile: our own name and tags in front of the model.
# Calls through it are metered under its ARN, and its tags make the LLM a separate
# line of cost wherever costs are grouped by tag. The model ID stays in configuration.

resource "aws_bedrock_inference_profile" "llm" {
  name        = local.profile_name
  description = "Generation model for the Topic 9 RAG service."

  model_source {
    copy_from = local.llm_source_arn
  }
}
