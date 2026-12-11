output "processor_name" {
  value = aws_lambda_function.processor.function_name
}

output "processor_arn" {
  value = aws_lambda_function.processor.arn
}

output "presign_name" {
  value = aws_lambda_function.presign.function_name
}

output "presign_arn" {
  value = aws_lambda_function.presign.arn
}

output "presign_invoke_arn" {
  value = aws_lambda_function.presign.invoke_arn
}

output "role_arns" {
  value = { for k, r in aws_iam_role.this : k => r.arn }
}
