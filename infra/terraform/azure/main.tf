# Azure for Students — cost-conscious Container Apps stack
# SAFETY: enable_provisioning defaults to false. Do NOT apply without COST_REPORT approval.

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
  }
}

provider "azurerm" {
  features {}
  # Uses Azure CLI login / subscription from `az account set`.
  # `terraform validate` works offline; `plan`/`apply` require `az` on PATH.
  skip_provider_registration = true
}

variable "enable_provisioning" {
  type        = bool
  default     = false
  description = "Must be true AND user approval recorded before create"
}

variable "location" {
  type    = string
  # Azure for Students region policy on this sub: canadacentral (and a few EU regions)
  default = "canadacentral"
}

variable "project_name" {
  type    = string
  default = "restoai"
}

variable "api_image" {
  type        = string
  default     = "ghcr.io/example/restaurantops-api:latest"
  description = "Replace with your ACR/GHCR image after first push"
}

variable "jwt_secret" {
  description = "JWT signing secret (min 32 chars). Required for production boot."
  type        = string
  sensitive   = true
  default     = ""
}

variable "api_key" {
  type      = string
  sensitive = true
  default   = "change-me"
}

locals {
  name = var.project_name
}

resource "azurerm_resource_group" "rg" {
  count    = var.enable_provisioning ? 1 : 0
  name     = "${local.name}-rg"
  location = var.location
  tags = {
    project = "restaurantops"
    purpose = "student-portfolio"
    cost    = "minimize"
  }
}

resource "azurerm_log_analytics_workspace" "law" {
  count               = var.enable_provisioning ? 1 : 0
  name                = "${local.name}-law"
  location            = azurerm_resource_group.rg[0].location
  resource_group_name = azurerm_resource_group.rg[0].name
  sku                 = "PerGB2018"
  retention_in_days   = 30
}

resource "azurerm_container_app_environment" "env" {
  count                      = var.enable_provisioning ? 1 : 0
  name                       = "${local.name}-cae"
  location                   = azurerm_resource_group.rg[0].location
  resource_group_name        = azurerm_resource_group.rg[0].name
  log_analytics_workspace_id = azurerm_log_analytics_workspace.law[0].id
}

resource "azurerm_container_app" "api" {
  count                        = var.enable_provisioning ? 1 : 0
  name                         = "${local.name}-api"
  container_app_environment_id = azurerm_container_app_environment.env[0].id
  resource_group_name          = azurerm_resource_group.rg[0].name
  revision_mode                = "Single"

  template {
    min_replicas = 0
    max_replicas = 1
    container {
      name   = "api"
      image  = var.api_image
      cpu    = 0.25
      memory = "0.5Gi"
      env {
        name  = "APP_ENV"
        value = "production"
      }
      env {
        name  = "MANAGER_AUTH_ENABLED"
        value = "false"
      }
      env {
        name  = "DEFAULT_VIDEO_SOURCE"
        value = "none"
      }
      env {
        name  = "SYNTHETIC_DEMO"
        value = "false"
      }
      env {
        name  = "INFERENCE_DEVICE"
        value = "cpu"
      }
      env {
        name  = "DATABASE_URL"
        value = "sqlite:////tmp/restaurantops.db"
      }
      env {
        name        = "API_KEY"
        secret_name = "api-key"
      }
      env {
        name        = "JWT_SECRET"
        secret_name = "jwt-secret"
      }
    }
  }

  secret {
    name  = "api-key"
    value = var.api_key
  }

  secret {
    name  = "jwt-secret"
    value = var.jwt_secret != "" ? var.jwt_secret : var.api_key
  }

  ingress {
    external_enabled = true
    target_port      = 8000
    transport        = "auto"
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }
}

output "resource_group" {
  value = try(azurerm_resource_group.rg[0].name, null)
}

output "container_app_fqdn" {
  value = try(azurerm_container_app.api[0].ingress[0].fqdn, null)
}

output "estimated_cost_note" {
  value = "See COST_REPORT.md — Consumption Container Apps + tiny logs; target experiment <$5"
}
