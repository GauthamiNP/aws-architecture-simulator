output "endpoint" {
  value = aws_db_instance.this.endpoint
}

output "master_user_secret_arn" {
  value       = one(aws_db_instance.this.master_user_secret[*].secret_arn)
  description = "Secrets Manager secret that holds the password."
}
