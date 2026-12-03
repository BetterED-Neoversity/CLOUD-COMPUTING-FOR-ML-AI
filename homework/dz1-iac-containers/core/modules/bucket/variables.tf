variable "name" {
  description = "Bucket name."
  type        = string
}

variable "component" {
  description = "Value of the tag component."
  type        = string
}

variable "versioning" {
  description = "Keep old versions of objects."
  type        = bool
}

variable "lifecycle_rules" {
  description = "Lifecycle rules: prefix (\"\" for the whole bucket), expiration_days and noncurrent_days (null to skip)."
  type = list(object({
    id              = string
    prefix          = string
    expiration_days = optional(number)
    noncurrent_days = optional(number)
  }))
}

variable "force_destroy" {
  description = "Allow destroy with objects inside."
  type        = bool
  default     = false
}
