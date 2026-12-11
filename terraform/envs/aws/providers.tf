# Provider para AWS real. Credenciales: perfil local (aws configure / AWS SSO).
provider "aws" {
  region  = var.region
  profile = var.aws_profile
}
