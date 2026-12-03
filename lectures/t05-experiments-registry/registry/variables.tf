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
  description = "Permissions boundary of every IAM role the stack creates. Set on every IAM role of this stack: the MLflow App service role, trainer and approver."
  type        = string
  default     = null
}

variable "manage_account_level" {
  description = "True in your own account. This stack creates nothing account level; the job log groups (core or the platform) are only read, in both modes."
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

variable "assume_role_principals" {
  description = "Who may assume the trainer and approver roles. Empty: the root of this account, so any user or SSO role of the account whose own policy allows sts:AssumeRole on them."
  type        = list(string)
  default     = []
}

variable "mlflow_model_registration_mode" {
  description = "AutoModelRegistrationDisabled: only ModelBuilder.register creates versions (basic variant). AutoModelRegistrationEnabled syncs the MLflow Model Registry into SageMaker Model Registry (harder variant). Only for your own App: the shared App of the course account keeps sync off."
  type        = string
  default     = "AutoModelRegistrationDisabled"

  validation {
    condition     = contains(["AutoModelRegistrationDisabled", "AutoModelRegistrationEnabled"], var.mlflow_model_registration_mode)
    error_message = "AutoModelRegistrationDisabled or AutoModelRegistrationEnabled."
  }
}

variable "mlflow_app_arn" {
  description = "ARN of the cohort's shared MLflow App in the course account (make init finds it). Empty in your own account: the stack creates its own App."
  type        = string
  default     = null

  validation {
    condition     = var.mlflow_app_arn == null || can(regex("^arn:aws:sagemaker:[a-z0-9-]+:[0-9]{12}:mlflow-app/", var.mlflow_app_arn))
    error_message = "The ARN of an MLflow App: arn:aws:sagemaker:<region>:<account>:mlflow-app/<id>."
  }
}
