output "database" {
  value = aws_glue_catalog_database.this.name
}

output "workgroups" {
  value = { for k, w in aws_athena_workgroup.this : k => w.name }
}

output "workgroup_arns" {
  value = { for k, w in aws_athena_workgroup.this : k => w.arn }
}
