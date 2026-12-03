# The four variables of every stack from Topic 3 on.

variable "owner" {
  description = "Your nick, the value of the tag owner (the same as in Topics 1-8)."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{0,20}$", var.owner))
    error_message = "Lowercase letters, digits and hyphens, up to 21 characters: it is part of the vector bucket name."
  }
}

variable "name_prefix" {
  description = "Start of every account-unique name: tlc in your own account, tlc-<owner> in the course account."
  type        = string
  default     = "tlc"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,30}[a-z0-9]$", var.name_prefix))
    error_message = "Lowercase letters, digits and hyphens, 3-32 characters."
  }
}

variable "permissions_boundary_arn" {
  description = "Boundary set on every IAM role of this stack. Null in your own account; the platform's ARN in the course account."
  type        = string
  default     = null
}

variable "manage_account_level" {
  description = "true in your own account: the stack turns on Bedrock model invocation logging. false in the course account: the platform owns it and the stack only reads its log group."
  type        = bool
  default     = true
}

# ---------------------------------------------------------------- where core and ingest are

variable "region" {
  description = "Region of the course."
  type        = string
  default     = "us-east-1"
}

variable "state_bucket" {
  description = "State bucket of `make bootstrap` (Topic 2); `make tfvars` reads it from core/backend.hcl."
  type        = string
}

variable "core_state_key" {
  description = "Key of the core state in the state bucket."
  type        = string
  default     = "core/terraform.tfstate"
}

variable "ingest_state_key" {
  description = "Key of the ingest state (Topic 3) in the state bucket."
  type        = string
  default     = "ingest/terraform.tfstate"
}

# ---------------------------------------------------------------- models

variable "embedding_model_id" {
  description = "Embedding model of the knowledge base. Titan Text Embeddings V2: English officially, other languages in preview."
  type        = string
  default     = "amazon.titan-embed-text-v2:0"
}

variable "embedding_dimensions" {
  description = "Vector size: Titan Text Embeddings V2 gives 256, 512 or 1024. The index is created with the same number."
  type        = number
  default     = 1024

  validation {
    condition     = contains([256, 512, 1024], var.embedding_dimensions)
    error_message = "Titan Text Embeddings V2 gives 256, 512 or 1024 dimensions."
  }
}

variable "llm_model_id" {
  description = "Foundation model ID or system inference profile ID. The course uses the US Geo system profile for Amazon Nova 2 Lite."
  type        = string
  default     = "us.amazon.nova-2-lite-v1:0"
}

variable "llm_model_regions" {
  description = "Regions where the model of the profile may run. One Region for an in-Region model; every destination Region of a us. profile (us-east-1, us-east-2, us-west-2). The IAM policy of the API lists the foundation model in each of them."
  type        = list(string)
  default     = ["us-east-1", "us-east-2", "us-west-2"]

  validation {
    condition     = length(var.llm_model_regions) > 0
    error_message = "At least one Region."
  }
}

variable "max_tokens" {
  description = "Output limit of one answer. Bedrock reserves input + max_tokens from the tokens-per-minute quota at the start of every request."
  type        = number
  default     = 512

  validation {
    condition     = var.max_tokens >= 16 && var.max_tokens <= 1024
    error_message = "16-1024: the answers of this service are short, a bigger limit only reserves more quota."
  }
}

variable "top_k" {
  description = "Chunks Retrieve returns for one question."
  type        = number
  default     = 5
}

# Prices of the configuration, USD, Standard tier, the in-Region/Geo rate of the US Geo profile
# (not the global cross-Region rate). `make prices` writes today's rates to prices.json
# (nova_2_lite_*); copy them here when they change, and override both when you change the model.
# The function multiplies them by the token counts of every answer. A calculation, not a bill line.
variable "price_input_per_1k" {
  description = "USD per 1 000 input tokens of the generation model."
  type        = number
  default     = 0.00033
}

variable "price_output_per_1k" {
  description = "USD per 1 000 output tokens of the generation model."
  type        = number
  default     = 0.00275
}

variable "price_query_embedding_per_1k" {
  description = "USD per 1 000 input tokens of the embedding model (the question is embedded by every Retrieve)."
  type        = number
  default     = 0.00002
}

variable "price_vector_query" {
  description = "USD per S3 Vectors query request (the request part only; data processed is extra and tiny at this size)."
  type        = number
  default     = 0.0000025
}

# ---------------------------------------------------------------- documents and sync

variable "docs_prefix" {
  description = "Zone of the bucket data with the documents of the knowledge base (core, Topic 2)."
  type        = string
  default     = "docs/"
}

variable "chunk_max_tokens" {
  description = "FIXED_SIZE chunking: tokens per chunk."
  type        = number
  default     = 300
}

variable "chunk_overlap_percentage" {
  description = "FIXED_SIZE chunking: overlap between neighbouring chunks, %."
  type        = number
  default     = 20
}

variable "sync_batching_window_s" {
  description = "How long the queue collects document events before the sync function runs: one ingestion job for a batch of files, not one per file."
  type        = number
  default     = 60
}

variable "sync_max_receive_count" {
  description = "Receives before an event moves to the DLQ. A batch that meets a running ingestion job is returned to the queue, so allow several rounds."
  type        = number
  default     = 10
}

# ---------------------------------------------------------------- the functions

variable "lambda_image_uri" {
  description = "The image target lambda of tlc-prep by digest: <repository url>@sha256:<digest>. `make image` writes it into image.auto.tfvars."
  type        = string

  validation {
    condition     = can(regex("@sha256:[0-9a-f]{64}$", var.lambda_image_uri))
    error_message = "Use the image by digest (…@sha256:<64 hex>), not by tag."
  }
}

variable "api_timeout_s" {
  description = "Timeout of the RAG API function, seconds: Retrieve plus a streamed answer."
  type        = number
  default     = 60
}

variable "api_memory_mb" {
  description = "Memory of the RAG API function, MB (a new account accepts at most 3 008 MB)."
  type        = number
  default     = 512
}

# ---------------------------------------------------------------- logs and alarms

variable "log_retention_days" {
  description = "Retention of the function and knowledge base log groups."
  type        = number
  default     = 14
}

variable "invocation_log_retention_days" {
  description = "Retention of the Bedrock invocation log group when this stack creates it: prompts and answers may hold personal data, so keep it short."
  type        = number
  default     = 7
}

variable "invocation_log_group_name" {
  description = "Log group of Bedrock model invocation logging. Empty in your own account: /aws/bedrock/<prefix>-invocations. In the course account: the name the teacher gives; empty there means the stack deploys without reading the log, and output observability.invocation_log_group is null."
  type        = string
  default     = ""
}

variable "invocation_logs_kms_key_arn" {
  description = "KMS key for the invocation log group this stack creates. Null: the default encryption of CloudWatch Logs (a customer key has a monthly fee)."
  type        = string
  default     = null
}

variable "throttle_metric_model_id" {
  description = "Value of the ModelId dimension under which AWS/Bedrock publishes the calls of the profile. Null: the ARN of the application inference profile."
  type        = string
  default     = null
}

variable "guardrail_profile_regions" {
  description = "Destination Regions of the guardrail profile us.guardrail.v1:0 that the guardrail of Topic 10 uses (Standard tier). The API role may apply the guardrail through the profile in each of them."
  type        = list(string)
  default     = ["us-east-1", "us-east-2", "us-west-2"]
}

variable "daily_cost_alarm_usd" {
  description = "Alarm when the calculated cost of the RAG service in one day reaches this sum, USD."
  type        = number
  default     = 1
}
