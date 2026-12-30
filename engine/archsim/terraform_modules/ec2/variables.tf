variable "name" {
  type = string
}

variable "subnet_id" {
  type = string
}

variable "security_group_ids" {
  type = list(string)
}

variable "instance_type" {
  type = string
}

variable "architecture" {
  type        = string
  default     = "x86_64"
  description = "Must match the instance type."

  validation {
    condition     = contains(["x86_64", "arm64"], var.architecture)
    error_message = "Use x86_64 or arm64."
  }
}

variable "instance_count" {
  type    = number
  default = 1
}

variable "volume_gb" {
  type    = number
  default = 20
}

variable "encrypted" {
  type    = bool
  default = true
}

variable "public_ip" {
  type    = bool
  default = false
}

variable "require_imdsv2" {
  type    = bool
  default = true
}

variable "s3_bucket_arns" {
  type        = list(string)
  default     = []
  description = "Buckets the instances may read and write."
}
