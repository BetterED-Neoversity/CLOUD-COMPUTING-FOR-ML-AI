# The four variables of every stack from Topic 3 on.

variable "owner" {
  description = "Your nick, the value of the tag owner (the same as in Topics 1-6)."
  type        = string
}

variable "name_prefix" {
  description = "Start of every account-unique name: tlc-<owner> in the course account (make tfvars writes it)."
  type        = string
  default     = "tlc"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,30}[a-z0-9]$", var.name_prefix))
    error_message = "Lowercase letters, digits and hyphens, 3-32 characters."
  }
}

variable "permissions_boundary_arn" {
  description = "Boundary of every IAM role this stack creates: the platform's, make tfvars reads it (scripts/platform_value.sh boundary)."
  type        = string
  default     = null
}

variable "manage_account_level" {
  description = "false in the course account (make tfvars writes it): the GitHub OIDC provider is the platform's, read, not created."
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

variable "serve_state_key" {
  description = "Key of the serve state (Topic 6)."
  type        = string
  default     = "serve/terraform.tfstate"
}

# ---------------------------------------------------------------- the pipeline and its trigger

variable "processing_image_uri" {
  description = "Image target processing of tlc-prep by digest, for every step of the pipeline. `make image` writes it into image.auto.tfvars."
  type        = string

  validation {
    condition     = can(regex("@sha256:[0-9a-f]{64}$", var.processing_image_uri))
    error_message = "Use the image by digest (…@sha256:<64 hex>), not by tag: a tag can point at another image tomorrow, and the cache of the steps would not notice."
  }
}

variable "trigger_enabled" {
  description = "State of the rule «new monthly manifest → pipeline». false until step 3 of the lab, so that nothing starts an execution by accident."
  type        = bool
  default     = false
}

variable "alert_email" {
  description = "E-mail for «pipeline execution Failed». Empty: the topic has no subscription. Confirm the subscription from the letter of AWS."
  type        = string
  default     = ""
}

# ---------------------------------------------------------------- CD

variable "lambda_image_uri" {
  description = "Image target lambda of tlc-prep by digest, with the module tlc_prep.cd_deploy. `make image` writes it into image.auto.tfvars."
  type        = string

  validation {
    condition     = can(regex("@sha256:[0-9a-f]{64}$", var.lambda_image_uri))
    error_message = "Use the image by digest (…@sha256:<64 hex>), not by tag."
  }
}

variable "endpoint_name" {
  description = "Endpoint of Topic 6. Empty: the output endpoint of the serve stack, otherwise <prefix>-eta."
  type        = string
  default     = ""
}

variable "variant_name" {
  description = "Production variant of the endpoint. Empty: from the serve stack, otherwise AllTraffic. A new version keeps it, so the metrics of Topic 8 do not break."
  type        = string
  default     = ""
}

variable "smoke_payload" {
  description = "One request the CD function sends after a deploy (JSON of the endpoint of Topic 6). Empty: no smoke test."
  type        = string
  default     = ""
}

variable "cd_timeout_s" {
  description = "Timeout of the CD function: a deploy and, if the smoke test fails, a rollback have to fit."
  type        = number
  default     = 900

  validation {
    condition     = var.cd_timeout_s >= 60 && var.cd_timeout_s <= 900
    error_message = "60-900 s: Lambda stops a function at 15 minutes."
  }
}

variable "log_retention_days" {
  description = "Retention of the log group of the CD function."
  type        = number
  default     = 14
}

# ---------------------------------------------------------------- CI

variable "github_repository" {
  description = "Your repository for CI, <owner>/<name>. Empty: no CI role (step 4 of the lab)."
  type        = string
  default     = ""

  validation {
    condition     = var.github_repository == "" || can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.github_repository))
    error_message = "Write the repository as <owner>/<name>, e.g. student/tlc-eta."
  }
}

variable "github_branch" {
  description = "The only branch whose workflow may update the pipeline."
  type        = string
  default     = "main"
}

variable "github_owner_id" {
  description = "Numeric id of the owner of the repository (gh api repos/<owner>/<repo> --jq .owner.id). Set it, with github_repo_id, for repositories whose OIDC sub has immutable ids (created after 2026-07-15)."
  type        = string
  default     = ""
}

variable "github_repo_id" {
  description = "Numeric id of the repository (gh api repos/<owner>/<repo> --jq .id)."
  type        = string
  default     = ""
}
