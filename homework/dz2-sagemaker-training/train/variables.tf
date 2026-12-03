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
  description = "Permissions boundary of every IAM role the stack creates. This stack creates no role: it attaches a policy to the core role."
  type        = string
  default     = null
}

variable "manage_account_level" {
  description = "True in your own account. The job log groups are account level and belong to core (or the platform); this stack only reads them, in both modes."
  type        = bool
  default     = true
}

variable "state_bucket" {
  description = "Bucket of the Terraform state, where core keeps core/terraform.tfstate (make bootstrap of homework 1)."
  type        = string
}

variable "core_state_key" {
  description = "Key of the core state in the state bucket."
  type        = string
  default     = "core/terraform.tfstate"
}
