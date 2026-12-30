variable "name" {
  type        = string
  description = "Shortened to the 32 characters AWS allows."
}

variable "vpc_id" {
  type = string
}

variable "subnet_ids" {
  type = list(string)
}

variable "security_group_ids" {
  type = list(string)
}

variable "internal" {
  type    = bool
  default = false
}

variable "certificate_arn" {
  type        = string
  default     = null
  description = "ACM certificate for the HTTPS listener."
}

variable "https" {
  type    = bool
  default = true
}

variable "http_redirect" {
  type    = bool
  default = true
}

variable "drop_invalid_headers" {
  type    = bool
  default = true
}

variable "deletion_protection" {
  type    = bool
  default = false
}

variable "health_check_path" {
  type    = string
  default = "/"
}

variable "targets" {
  description = "Instances that receive traffic."
  default     = []
  type = list(object({
    instance_id = string
    port        = number
  }))
}
