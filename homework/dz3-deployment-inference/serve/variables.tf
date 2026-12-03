variable "region" {
  description = "Region of the course."
  type        = string
  default     = "us-east-1"
}

variable "owner" {
  description = "Your nick, the value of the tag owner."
  type        = string
}

variable "name_prefix" {
  description = "Start of every account-unique name: tlc in your own account, tlc-<owner> in the course account."
  type        = string
  default     = "tlc"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,30}$", var.name_prefix))
    error_message = "Lowercase letters, digits and hyphens, 2-31 characters."
  }
}

variable "permissions_boundary_arn" {
  description = "Permissions boundary of every IAM role the stack creates (null in your own account)."
  type        = string
  default     = null
}

variable "manage_account_level" {
  description = "True in your own account. This stack has no account-level resource, so the switch changes nothing here; it is kept for the same four variables in every stack."
  type        = bool
  default     = true
}

variable "state_bucket" {
  description = "Bucket of the Terraform state (make bootstrap of homework 1)."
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

variable "lambda_image_uri" {
  description = "tlc-prep image, target lambda, by digest: <ecr>/tlc-prep@sha256:... (make image-lambda prints it)."
  type        = string
}

variable "endpoint_name" {
  description = "Name of the serverless endpoint that deploy/deploy.py created; empty means <prefix>-eta."
  type        = string
  default     = ""
}

variable "variant_name" {
  description = "Production variant of the serverless endpoint."
  type        = string
  default     = "AllTraffic"
}

variable "client_principal_arns" {
  description = "IAM roles (not sessions) that may call the Function URL besides the replay loader: your own role, a teammate's. make tfvars puts your role here."
  type        = list(string)
  default     = []
}

variable "log_retention_days" {
  description = "Retention of the log groups of the front and the replay loader."
  type        = number
  default     = 14
}

variable "front_memory_mb" {
  description = "Memory of the front function."
  type        = number
  default     = 256
}

variable "front_timeout_s" {
  description = "Timeout of the front: InvokeEndpoint may wait up to 60 s for a cold serverless endpoint."
  type        = number
  default     = 70
}

variable "max_instances" {
  description = "Most trips the front accepts in one request."
  type        = number
  default     = 500
}

variable "latency_p95_ms" {
  description = "Threshold of the p95 alarm on ModelLatency, milliseconds (the metric itself is in microseconds)."
  type        = number
  default     = 500
}

variable "errors_5xx_per_5min" {
  description = "Server errors of the endpoint in 5 minutes above which the 5XX alarm fires."
  type        = number
  default     = 0
}

variable "replay_enabled" {
  description = "Schedule of the replay loader: false until `make replay-on` (step 2 of homework 3), which writes replay.auto.tfvars so later plans keep it."
  type        = bool
  default     = false
}

variable "replay_start" {
  description = "First value of ReplayStart in Parameter Store; Terraform does not change it later."
  type        = string
  default     = "2024-12-24"

  validation {
    condition     = can(regex("^\\d{4}-\\d{2}-\\d{2}$", var.replay_start))
    error_message = "YYYY-MM-DD."
  }
}

variable "replay_end_date" {
  description = "EndDate of the replay schedule, UTC, YYYY-MM-DDTHH:MM:SSZ: the end of week 4 (homework 4)."
  type        = string
  default     = null
}

variable "replay_switch_at" {
  description = "When ReplayStart switches to January 2025: the first day of week 4, UTC, YYYY-MM-DDTHH:MM:SS (no Z). null: no switch schedule."
  type        = string
  default     = null
}

variable "replay_switch_to" {
  description = "Value of ReplayStart after the switch (homework 4 of Topic 8 starts with 3 January 2025)."
  type        = string
  default     = "2025-01-03"
}
