output "certificate_record" {
  description = "Add this CNAME at Hostinger before the full apply; it proves the domain is ours."
  value = [for o in aws_acm_certificate.compiler.domain_validation_options :
  { name = o.resource_record_name, value = o.resource_record_value }]
}

output "domain_record" {
  description = "Point the domain at this with a CNAME."
  value       = aws_apigatewayv2_domain_name.compiler.domain_name_configuration[0].target_domain_name
}

output "generated_url" {
  value = "${aws_apigatewayv2_api.compiler.api_endpoint}/builds/sync"
}

output "repository_url" {
  value = aws_ecr_repository.compiler.repository_url
}

output "deploy_role_arn" {
  description = "Set as the AWS_DEPLOY_ROLE_ARN repository variable."
  value       = aws_iam_role.deploy.arn
}

output "owner_key" {
  description = "NANTEX_API_KEY: skips the per-user limits."
  value       = random_password.owner_key.result
  sensitive   = true
}
