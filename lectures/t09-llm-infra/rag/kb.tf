# The knowledge base over the zone docs/ of bucket data (core, Topic 2).

resource "aws_bedrockagent_knowledge_base" "rag" {
  name        = local.kb_name
  description = "Dataset assistant: TLC data dictionary and the course system reference (Topic 9)."
  role_arn    = aws_iam_role.kb.arn

  knowledge_base_configuration {
    type = "VECTOR"
    vector_knowledge_base_configuration {
      embedding_model_arn = local.embedding_model_arn
      embedding_model_configuration {
        bedrock_embedding_model_configuration {
          dimensions          = var.embedding_dimensions
          embedding_data_type = "FLOAT32"
        }
      }
    }
  }

  storage_configuration {
    type = "S3_VECTORS"
    s3_vectors_configuration {
      index_arn = aws_s3vectors_index.docs.index_arn
    }
  }

  # The role must be able to read docs/, embed and write vectors before the KB is created.
  depends_on = [aws_iam_role_policy.kb]
}

resource "aws_bedrockagent_data_source" "docs" {
  name              = "docs"
  knowledge_base_id = aws_bedrockagent_knowledge_base.rag.id
  # Delete: removing the data source also removes its vectors from the index.
  data_deletion_policy = "DELETE"

  data_source_configuration {
    type = "S3"
    s3_configuration {
      bucket_arn         = local.data_bucket_arn
      inclusion_prefixes = [var.docs_prefix]
    }
  }

  vector_ingestion_configuration {
    chunking_configuration {
      chunking_strategy = "FIXED_SIZE"
      fixed_size_chunking_configuration {
        max_tokens         = var.chunk_max_tokens
        overlap_percentage = var.chunk_overlap_percentage
      }
    }
  }
}

# File-level vended logs require permissions to configure the destination's log policy.
# In the course account students use job statistics and their sync Lambda's own logs.
resource "aws_cloudwatch_log_group" "kb" {
  count = var.manage_account_level ? 1 : 0

  name              = local.kb_log_group
  retention_in_days = var.log_retention_days
  tags = {
    component = "observability"
  }
}

resource "aws_cloudwatch_log_delivery_source" "kb" {
  count = var.manage_account_level ? 1 : 0

  name         = "${var.name_prefix}-rag-kb"
  log_type     = "APPLICATION_LOGS"
  resource_arn = aws_bedrockagent_knowledge_base.rag.arn
}

resource "aws_cloudwatch_log_delivery_destination" "kb" {
  count = var.manage_account_level ? 1 : 0

  name          = "${var.name_prefix}-rag-kb"
  output_format = "json"
  delivery_destination_configuration {
    destination_resource_arn = aws_cloudwatch_log_group.kb[0].arn
  }
}

resource "aws_cloudwatch_log_delivery" "kb" {
  count = var.manage_account_level ? 1 : 0

  delivery_source_name     = aws_cloudwatch_log_delivery_source.kb[0].name
  delivery_destination_arn = aws_cloudwatch_log_delivery_destination.kb[0].arn
}
