# The four variables of every stack from Topic 3 on.

variable "owner" {
  description = "Your nick, the value of the tag owner (the same as in Topics 1-7)."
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
  description = "Boundary of every IAM role this stack creates (the roles of the EventBridge rule and of the schedule). Null in your own account."
  type        = string
  default     = null
}

variable "manage_account_level" {
  description = "true in your own account, false in the course account. This stack has no account-level resource, so the variable changes nothing here."
  type        = bool
  default     = true
}

variable "region" {
  description = "Region of the course."
  type        = string
  default     = "us-east-1"
}

variable "state_bucket" {
  description = "State bucket of `make bootstrap` (Topic 2); `make tfvars` reads it from core/backend.hcl."
  type        = string
}

# ---------------------------------------------------------------- notifications

variable "alert_email" {
  description = "E-mail for the alarms. Empty: the topic has no subscription. Confirm the subscription from the letter of AWS."
  type        = string
  default     = ""
}

# ---------------------------------------------------------------- service alarms

variable "composite_alarms_enabled" {
  description = "Instructor only: create composite alarms. CloudWatch requires PutCompositeAlarm with resource *."
  type        = bool
  default     = false
}

variable "latency_p95_ms" {
  description = "Threshold of the p95 of ModelLatency, milliseconds (the metric itself is in microseconds)."
  type        = number
  default     = 500
}

variable "errors_5xx_per_5min" {
  description = "Alarm when Invocation5XXErrors over 5 minutes is above this number in 2 of 3 periods. The replay sends at most one request per 5 minutes, so 0."
  type        = number
  default     = 0
}

variable "anomaly_band_width" {
  description = "Width of the anomaly detection band in standard deviations (ANOMALY_DETECTION_BAND(m1, width))."
  type        = number
  default     = 2
}

variable "anomaly_detector_file" {
  description = "Input of put-anomaly-detector written by `make exclusions` (scripts/exclusions.py); without it the detector has no excluded days."
  type        = string
  default     = "anomaly-detector.json"
}

# ---------------------------------------------------------------- monitoring

variable "calibration_csv" {
  description = "Thresholds of the monitoring alarms (monitor/calibrate.py). A row with an empty threshold creates no alarm."
  type        = string
  default     = "calibration.csv"
}

variable "monitor_schedule" {
  description = "When the monitoring pipeline runs, UTC: 30 minutes after the replay day boundary (`make schedule-time` prints it)."
  type        = string
  default     = "cron(30 1 * * ? *)"
}

variable "monitor_schedule_end" {
  description = "Last moment of the daily monitoring run, UTC, e.g. YYYY-MM-DDT00:00:00Z. `make tfvars` sets it 14 days ahead; null is allowed only while the schedule is disabled."
  type        = string
  default     = null
}

variable "monitor_day" {
  description = "Use latest for daily monitoring or pin a verified historical day for an instructor rehearsal."
  type        = string
  default     = "latest"

  validation {
    condition     = var.monitor_day == "latest" || can(formatdate("YYYY-MM-DD", "${var.monitor_day}T00:00:00Z"))
    error_message = "Set monitor_day to latest or a valid YYYY-MM-DD date."
  }
}

variable "monitor_schedule_enabled" {
  description = "false pauses the daily run without deleting it."
  type        = bool
  default     = false
}

# ---------------------------------------------------------------- the loop

variable "retrain_rule_enabled" {
  description = "Enable delivery of live alarm events to the training pipeline."
  type        = bool
  default     = false
}

variable "train_from" {
  description = "TrainFrom of the retraining that the alarm starts: the day the CBD fee began."
  type        = string
  default     = "2025-01-05"
}

variable "retrain_run_tag" {
  description = "A fixed, unused tag for an instructor rehearsal on an already processed training window."
  type        = string
  default     = ""

  validation {
    condition     = can(regex("^[a-zA-Z0-9-]{0,40}$", var.retrain_run_tag))
    error_message = "Use up to 40 letters, digits or hyphens for the retraining run tag."
  }
}

variable "new_month" {
  description = "Month whose manifest the retraining gets as NewMonthManifest (the gate month)."
  type        = string
  default     = "2025-02"
}
