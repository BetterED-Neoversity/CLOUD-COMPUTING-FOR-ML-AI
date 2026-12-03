# Vector store of the knowledge base: an S3 vector bucket with one index.
# Idle, it costs only the stored vectors; there is no cluster that runs by the hour.

resource "aws_s3vectors_vector_bucket" "rag" {
  vector_bucket_name = local.vector_bucket
  # `make down` after homework 5 removes the vectors with the bucket.
  force_destroy = true
}

resource "aws_s3vectors_index" "docs" {
  vector_bucket_name = aws_s3vectors_vector_bucket.rag.vector_bucket_name
  index_name         = local.vector_index
  # The same size and type the embedding model writes: Titan V2, float32.
  data_type       = "float32"
  dimension       = var.embedding_dimensions
  distance_metric = "cosine"

  # The knowledge base stores the chunk text and its own metadata with every vector.
  # Filterable metadata is limited per vector, so these two keys must be non-filterable.
  metadata_configuration {
    non_filterable_metadata_keys = ["AMAZON_BEDROCK_TEXT", "AMAZON_BEDROCK_METADATA"]
  }
}
