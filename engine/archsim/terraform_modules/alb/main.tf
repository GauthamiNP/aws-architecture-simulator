locals {
  short_name = trim(substr(var.name, 0, 32), "-")
}

resource "aws_lb" "this" {
  name                       = local.short_name
  load_balancer_type         = "application"
  internal                   = var.internal
  subnets                    = var.subnet_ids
  security_groups            = var.security_group_ids
  drop_invalid_header_fields = var.drop_invalid_headers
  enable_deletion_protection = var.deletion_protection
}

resource "aws_lb_target_group" "this" {
  name_prefix = "web-"
  port        = 80
  protocol    = "HTTP"
  vpc_id      = var.vpc_id

  health_check {
    path    = var.health_check_path
    matcher = "200-399"
  }

  tags = { Name = var.name }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_lb_target_group_attachment" "this" {
  count = length(var.targets)

  target_group_arn = aws_lb_target_group.this.arn
  target_id        = var.targets[count.index].instance_id
  port             = var.targets[count.index].port
}

resource "aws_lb_listener" "https" {
  count = var.https ? 1 : 0

  load_balancer_arn = aws_lb.this.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.certificate_arn

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.this.arn
  }
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.this.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = var.https && var.http_redirect ? "redirect" : "forward"
    target_group_arn = var.https && var.http_redirect ? null : aws_lb_target_group.this.arn

    dynamic "redirect" {
      for_each = var.https && var.http_redirect ? [1] : []

      content {
        port        = "443"
        protocol    = "HTTPS"
        status_code = "HTTP_301"
      }
    }
  }
}
