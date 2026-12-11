# Estado remoto recomendado para trabajo en equipo (crear el bucket una vez y descomentar).
# terraform {
#   backend "s3" {
#     bucket       = "agrosense-tfstate-<ACCOUNT_ID>"
#     key          = "agrosense/aws/terraform.tfstate"
#     region       = "us-east-1"
#     encrypt      = true
#     use_lockfile = true
#   }
# }
