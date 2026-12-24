# State is in HCP Terraform, in local execution mode, named by the environment:
#   export TF_CLOUD_ORGANIZATION=<org> TF_WORKSPACE=nantex-prod
terraform {
  required_version = ">= 1.9"

  cloud {}

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.66"
    }
    github = {
      source  = "integrations/github"
      version = "~> 6.6"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.7"
    }
  }
}

provider "aws" {
  profile = var.aws_profile
  region  = var.aws_region
}

# Reads GITHUB_TOKEN from the environment.
provider "github" {
  owner = "Nandisha-D"
}
