terraform {
  required_version = ">= 1.9"
  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 6.0" }
    archive = { source = "hashicorp/archive", version = "~> 2.4" }
    random  = { source = "hashicorp/random", version = "~> 3.6" }
  }
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "perfil" {
  type    = string
  default = "default"
}

variable "expira" {
  description = "Fecha en que esta demo ya debería estar borrada (etiqueta ExpiresOn)"
  type        = string
  default     = "2026-12-20"
}

provider "aws" {
  region  = var.region
  profile = var.perfil
  default_tags {
    tags = {
      Project            = "day-of-data-lima-2026-friodemo"
      Environment        = "demo"
      ManagedBy          = "terraform"
      Owner              = "data-ai-architecture"
      Domain             = "reparto-refrigerado"
      CostCenter         = "operaciones"
      DataClassification = "internal"
      ExpiresOn          = var.expira
    }
  }
}

locals {
  prefijo = "frio-demo"
}
