variable "name" {
  type        = string
  description = "Prefix of the bucket name. AWS adds a unique suffix."
}

variable "block_public_access" {
  type    = bool
  default = true
}

variable "public_read" {
  type    = bool
  default = false
}

variable "versioning" {
  type    = bool
  default = true
}

variable "tls_only" {
  type    = bool
  default = true
}
