# The four variables of every stack from Topic 3 on.

variable "owner" {
  description = "Your nick, the value of the tag owner (the same as in Topics 1-9)."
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
  description = "Boundary of every IAM role the student creates. This stack creates no role, so the variable is here only for the same interface in every stack."
  type        = string
  default     = null
}

variable "manage_account_level" {
  description = "true in your own account: the stack creates the data-events trail and the external access analyzer. false in the course account: both belong to the platform and the stack only reads."
  type        = bool
  default     = true
}

# ---------------------------------------------------------------- where the earlier stacks are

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
  description = "Key of the core state (Topic 2)."
  type        = string
  default     = "core/terraform.tfstate"
}

variable "ingest_state_key" {
  description = "Key of the ingest state (Topic 3)."
  type        = string
  default     = "ingest/terraform.tfstate"
}

variable "rag_state_key" {
  description = "Key of the rag state (Topic 9)."
  type        = string
  default     = "rag/terraform.tfstate"
}

# ---------------------------------------------------------------- the guardrail

variable "guardrail_profile" {
  description = "Guardrail profile of cross-Region inference that the Standard tier requires. From us-east-1 the requests are processed in us-east-1, us-east-2 or us-west-2."
  type        = string
  default     = "us.guardrail.v1:0"
}

variable "content_filter_strength" {
  description = "Strength of the content filters on input and output: NONE, LOW, MEDIUM or HIGH. Lower it when the red-team shows false positives."
  type        = string
  default     = "HIGH"

  validation {
    condition     = contains(["NONE", "LOW", "MEDIUM", "HIGH"], var.content_filter_strength)
    error_message = "NONE, LOW, MEDIUM or HIGH."
  }
}

variable "prompt_attack_strength" {
  description = "Strength of the Prompt Attack filter on input (it has no output side)."
  type        = string
  default     = "HIGH"

  validation {
    condition     = contains(["NONE", "LOW", "MEDIUM", "HIGH"], var.prompt_attack_strength)
    error_message = "NONE, LOW, MEDIUM or HIGH."
  }
}

variable "enable_grounding_guardrail" {
  description = "Create a separate guardrail for the optional English grounding example."
  type        = bool
  default     = false
}

variable "grounding_threshold" {
  description = "Threshold of the contextual grounding and relevance checks (0-0.99): an answer scored below it is blocked."
  type        = number
  default     = 0.7

  validation {
    condition     = var.grounding_threshold >= 0 && var.grounding_threshold < 1
    error_message = "0 to 0.99."
  }
}

# ---------------------------------------------------------------- the audit trail

variable "trail_logs_location" {
  description = "Where the trails write, up to and without the Region: s3://<bucket>/<prefix>/AWSLogs/<account>/CloudTrail. Null: the logs bucket of core (prefix cloudtrail). In the course account make tfvars writes the location of the platform's trails."
  type        = string
  default     = null

  validation {
    condition     = var.trail_logs_location == null || can(regex("^s3://[a-z0-9.-]+/.*CloudTrail$", var.trail_logs_location))
    error_message = "s3://<bucket>/…/AWSLogs/<account>/CloudTrail, without a trailing slash and without the Region."
  }
}

variable "audit_since" {
  description = "First day of the partition projection of the trail table, yyyy/MM/dd: the start of the course."
  type        = string
  default     = "2025/01/01"

  validation {
    condition     = can(regex("^[0-9]{4}/[0-9]{2}/[0-9]{2}$", var.audit_since))
    error_message = "yyyy/MM/dd, e.g. 2025/01/01."
  }
}
