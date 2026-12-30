variable "name" {
  type = string
}

variable "subnet_ids" {
  type = list(string)
}

variable "security_group_ids" {
  type = list(string)
}

variable "engine" {
  type = string

  validation {
    condition     = contains(["postgres", "mysql"], var.engine)
    error_message = "Use postgres or mysql."
  }
}

variable "engine_version" {
  type        = string
  default     = null
  description = "Leave empty for the default version of the engine."
}

variable "instance_class" {
  type = string
}

variable "storage_gb" {
  type    = number
  default = 20
}

variable "multi_az" {
  type    = bool
  default = false
}

variable "encrypted" {
  type    = bool
  default = true
}

variable "publicly_accessible" {
  type    = bool
  default = false
}

variable "backup_days" {
  type    = number
  default = 7
}

variable "deletion_protection" {
  type    = bool
  default = true
}
