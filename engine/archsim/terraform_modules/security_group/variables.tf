variable "name" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "ingress" {
  description = "Inbound TCP rules. Set exactly one of cidr, security_group_id or self."
  default     = {}
  type = map(object({
    from              = number
    to                = number
    cidr              = optional(string)
    security_group_id = optional(string)
    self              = optional(bool, false)
  }))
}
