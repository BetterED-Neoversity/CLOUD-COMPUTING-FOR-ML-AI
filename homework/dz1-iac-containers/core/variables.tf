variable "region" {
  description = "Region of the course."
  type        = string
  default     = "us-east-1"
}

variable "owner" {
  description = "Your nick, the value of the tag owner (the same as in make start and in Topic 1)."
  type        = string
}

variable "data_bucket" {
  description = "Name of the data bucket, tlc-data-<owner>-<number>: make start creates it (or Topic 1 did). It becomes the bucket data."
  type        = string

  validation {
    condition     = can(regex("^tlc-data-[a-z0-9-]+$", var.data_bucket))
    error_message = "The Topic 1 bucket is named tlc-data-<owner>-<number>."
  }
}

variable "name_prefix" {
  description = "Prefix of every account-unique name: tlc in your own account, tlc-<owner> in the course account."
  type        = string
  default     = "tlc"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]*[a-z0-9]$", var.name_prefix))
    error_message = "Lowercase letters, digits and hyphens, for example tlc or tlc-student."
  }
}

variable "permissions_boundary_arn" {
  description = "Permissions boundary set on every role of the stack. Null in your own account; in the course account the platform's ARN."
  type        = string
  default     = null
}

variable "manage_account_level" {
  description = "true in your own account: the stack creates the trail, the CUR 2.0 export, the cost tags, the budget and the SageMaker AI log groups. false in the course account: the platform owns them and the stack only reads."
  type        = bool
  default     = true
}

variable "platform_trail_arn" {
  description = "Course account only: ARN of the platform's management-events trail. Output trail_arn passes it on."
  type        = string
  default     = null
}

variable "platform_cur_export_arn" {
  description = "Course account only: ARN of the platform's CUR 2.0 export, or null if there is none."
  type        = string
  default     = null
}

variable "platform_budget_name" {
  description = "Course account only: name of the platform's course budget."
  type        = string
  default     = null
}

variable "log_retention_days" {
  description = "Retention of every log group of the stack."
  type        = number
  default     = 14
}

variable "operator_principal_arn" {
  description = "Who may assume <prefix>-operator. Empty: the identity that runs Terraform (your `aws login --profile course-login` session in the course account, or your admin user)."
  type        = string
  default     = ""
}

variable "operator_can_pass_role" {
  description = "PassRole exercise: false gives the AccessDenied, true adds iam:PassRole with iam:PassedToService."
  type        = bool
  default     = false
}

variable "budget_limit_usd" {
  description = "Monthly limit of the budget, USD."
  type        = number
  default     = 20
}

variable "alert_email" {
  description = "E-mail for the budget notifications. Empty: an SNS topic without subscriptions receives them."
  type        = string
  default     = ""
}

variable "budget_tag_scope" {
  description = "Count only the costs with this tag (key = value). Null: the whole account."
  type        = object({ key = string, value = string })
  default     = null
}

variable "activate_cost_allocation_tags" {
  description = "Activate the tags course and component for cost allocation (only with manage_account_level). Possible only in a standalone or management account."
  type        = bool
  default     = true
}

variable "force_destroy" {
  description = "Let `terraform destroy` remove buckets with objects and the ECR repository with images. Only at the end of the course."
  type        = bool
  default     = false
}
