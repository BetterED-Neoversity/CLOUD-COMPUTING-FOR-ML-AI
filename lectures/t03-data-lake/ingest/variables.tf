# The four variables of every stack from Topic 3 on.

variable "owner" {
  description = "Your nick, the value of the tag owner (the same as in Topics 1-2)."
  type        = string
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
  description = "Boundary of every IAM role the student creates. This stack creates no role: the validator uses the role of core, so the variable is here only for the same interface in every stack."
  type        = string
  default     = null
}

variable "manage_account_level" {
  description = "true in your own account, false in the course account. This stack has no account-level resource, so the variable changes nothing here."
  type        = bool
  default     = true
}

# ---------------------------------------------------------------- where core is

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

variable "create_log_group" {
  description = "Create /aws/lambda/<function> here. Keep false: core of Topic 2 creates /aws/lambda/<prefix>-validator with any prefix."
  type        = bool
  default     = false
}

variable "log_retention_days" {
  description = "Retention of the function's log group when this stack creates it."
  type        = number
  default     = 14
}

# ---------------------------------------------------------------- the function

variable "lambda_image_uri" {
  description = "The image target lambda of tlc-prep by digest: <repository url>@sha256:<digest>. `make image` writes it into image.auto.tfvars."
  type        = string

  validation {
    condition     = can(regex("@sha256:[0-9a-f]{64}$", var.lambda_image_uri))
    error_message = "Use the image by digest (…@sha256:<64 hex>), not by tag: a tag can point at another image tomorrow."
  }
}

variable "function_timeout_s" {
  description = "Timeout of one invocation, seconds."
  type        = number
  default     = 10
}

variable "function_memory_mb" {
  description = "Memory of the function, MB. The account's memory quota may be lower than the service maximum: check it before raising."
  type        = number
  default     = 1024

  validation {
    condition     = var.function_memory_mb >= 128 && var.function_memory_mb <= 10240
    error_message = "Lambda accepts 128-10240 MB."
  }
}

variable "schema_version" {
  description = "Version of the data contract the validator applies (tlc_prep/contracts/<dataset>_<version>.json)."
  type        = string
  default     = "v1"
}

variable "rules_commit" {
  description = "Git commit of the rules, written into every manifest. Empty: the validator hashes the contracts and the rules."
  type        = string
  default     = ""
}

# ---------------------------------------------------------------- the queue

variable "visibility_timeout_s" {
  description = "Visibility timeout of the queue, seconds: at least 6 × the function timeout."
  type        = number
  default     = 60

  validation {
    condition     = var.visibility_timeout_s >= 6 * var.function_timeout_s
    error_message = "The visibility timeout must be at least 6 × function_timeout_s, or a slow invocation sees its message delivered again."
  }
}

variable "max_receive_count" {
  description = "Receives before a message moves to the DLQ."
  type        = number
  default     = 5
}

variable "maximum_concurrency" {
  description = "At most this many concurrent invocations from the queue (2-1000). Lambda concurrency is per account and shared by everyone in it."
  type        = number
  default     = 2

  validation {
    condition     = var.maximum_concurrency >= 2 && var.maximum_concurrency <= 1000
    error_message = "MaximumConcurrency accepts 2-1000."
  }
}

variable "batch_size" {
  description = "Messages per invocation. One file per invocation: a timeout on one file does not retry the others."
  type        = number
  default     = 1
}

# ---------------------------------------------------------------- alerts and Athena

variable "alert_email" {
  description = "E-mail for the alarm «DLQ > 0». Empty: the topic has no subscription. Confirm the subscription from the letter of AWS."
  type        = string
  default     = ""
}

variable "athena_bytes_scanned_cutoff" {
  description = "Scan limit of one query in the workgroup, bytes (minimum 10 MB). 1 GiB stops a forgotten SELECT * on a year of Yellow taxi."
  type        = number
  default     = 1073741824
}
