variable "name" {
  type        = string
  description = "Prefix for resource names."
}

variable "cidr" {
  type        = string
  description = "IPv4 range of the VPC."
}

variable "internet_gateway" {
  type    = bool
  default = true
}

variable "flow_logs" {
  type        = bool
  default     = false
  description = "Send VPC flow logs to CloudWatch."
}

variable "s3_endpoint" {
  type        = bool
  default     = false
  description = "Route S3 traffic through a free gateway endpoint."
}

variable "subnets" {
  description = "Subnets by key. nat names an entry of nat_gateways."
  type = map(object({
    cidr   = string
    az     = string
    public = bool
    nat    = optional(string)
  }))
}

variable "nat_gateways" {
  type        = map(string)
  default     = {}
  description = "NAT gateway key => key of the public subnet that hosts it."
}
