data "aws_caller_identity" "current" {}

locals {
  name = "nantex-compiler"
}

resource "aws_ecr_repository" "compiler" {
  name                 = local.name
  image_tag_mutability = "MUTABLE"
}

resource "aws_ecr_lifecycle_policy" "compiler" {
  repository = aws_ecr_repository.compiler.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 3 images"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 3 }
      action       = { type = "expire" }
    }]
  })
}

resource "aws_dynamodb_table" "counters" {
  name         = "nantex-counters"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"

  attribute {
    name = "id"
    type = "S"
  }

  ttl {
    attribute_name = "expires"
    enabled        = true
  }
}

resource "aws_cloudwatch_log_group" "compiler" {
  name              = "/aws/lambda/${local.name}"
  retention_in_days = 90
}

resource "aws_iam_role" "compiler" {
  name = local.name
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "compiler" {
  name = "logs-and-counters"
  role = aws_iam_role.compiler.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.compiler.arn}:*"
      },
      {
        Effect   = "Allow"
        Action   = "dynamodb:UpdateItem"
        Resource = aws_dynamodb_table.counters.arn
      },
    ]
  })
}

resource "random_password" "owner_key" {
  length  = 40
  special = false
}

resource "random_password" "user_id_secret" {
  length  = 40
  special = false
}

# No reserved concurrency: the account's quota is 10, which is too low to reserve from
# and is itself the cap.
resource "aws_lambda_function" "compiler" {
  function_name = local.name
  role          = aws_iam_role.compiler.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.compiler.repository_url}:bootstrap"
  architectures = ["arm64"]
  memory_size   = 2048
  timeout       = 29

  ephemeral_storage {
    size = 1024
  }

  environment {
    variables = {
      COMPILE_TIMEOUT     = "25"
      COUNTER_TABLE       = aws_dynamodb_table.counters.name
      LIMIT_PER_MINUTE    = tostring(var.limits.per_minute)
      LIMIT_PER_DAY       = tostring(var.limits.per_day)
      LIMIT_TOTAL_PER_DAY = tostring(var.limits.total_per_day)
      OWNER_KEY           = random_password.owner_key.result
      USER_ID_SECRET      = random_password.user_id_secret.result
    }
  }

  depends_on = [aws_cloudwatch_log_group.compiler, aws_iam_role_policy.compiler]

  # The Compiler workflow deploys each new image.
  lifecycle {
    ignore_changes = [image_uri]
  }
}

resource "aws_apigatewayv2_api" "compiler" {
  name          = local.name
  protocol_type = "HTTP"
  # Only the custom domain, once released, is a promise; the generated one stays on for
  # smoke tests before DNS exists.
}

resource "aws_apigatewayv2_integration" "compiler" {
  api_id                 = aws_apigatewayv2_api.compiler.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.compiler.invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 30000
}

resource "aws_apigatewayv2_route" "build" {
  api_id    = aws_apigatewayv2_api.compiler.id
  route_key = "POST /builds/sync"
  target    = "integrations/${aws_apigatewayv2_integration.compiler.id}"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.compiler.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_rate_limit  = 10
    throttling_burst_limit = 20
  }
}

resource "aws_lambda_permission" "gateway" {
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.compiler.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.compiler.execution_arn}/*/*"
}

# DNS is at Hostinger: add the records in the outputs there by hand.
resource "aws_acm_certificate" "compiler" {
  domain_name       = var.domain
  validation_method = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_acm_certificate_validation" "compiler" {
  certificate_arn = aws_acm_certificate.compiler.arn
}

resource "aws_apigatewayv2_domain_name" "compiler" {
  domain_name = var.domain

  domain_name_configuration {
    certificate_arn = aws_acm_certificate_validation.compiler.certificate_arn
    endpoint_type   = "REGIONAL"
    security_policy = "TLS_1_2"
  }
}

resource "aws_apigatewayv2_api_mapping" "compiler" {
  api_id      = aws_apigatewayv2_api.compiler.id
  domain_name = aws_apigatewayv2_domain_name.compiler.id
  stage       = aws_apigatewayv2_stage.default.id
}

# Scoped to these services: the account runs other things that cost more than this.
resource "aws_budgets_budget" "compiler" {
  name         = local.name
  budget_type  = "COST"
  limit_amount = "5"
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_filter {
    name   = "Service"
    values = ["AWS Lambda", "Amazon API Gateway", "Amazon DynamoDB"]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_email]
  }
}
