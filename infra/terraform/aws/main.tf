# OPTIONAL cloud template — do NOT apply without confirmed free-tier / academy access.
# This file is intentionally incomplete for secrets and does not auto-provision paid resources.
#
# Estimated monthly cost if applied on a small always-on EC2 (ORDER OF MAGNITUDE ONLY):
# - t3.small EC2 (API + optional CPU inference): ~$15–25/mo on-demand (often $0 on credits)
# - 20 GB gp3 EBS: ~$1.6/mo
# - S3 standard 5 GB artifacts: < $0.15/mo
# - Data transfer: variable; keep edge inference local to avoid video egress
#
# Prefer: run CV on the restaurant edge laptop; host only API/DB/dashboard in cloud.

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "project_name" {
  type    = string
  default = "restaurantops"
}

variable "enable_provisioning" {
  description = "Safety latch. Keep false until cloud access is confirmed."
  type        = bool
  default     = false
}

resource "aws_s3_bucket" "artifacts" {
  count  = var.enable_provisioning ? 1 : 0
  bucket = "${var.project_name}-artifacts-${var.aws_region}"

  tags = {
    Project = var.project_name
    Purpose = "Model artifacts and non-video operational exports"
  }
}

# EC2 instance intentionally omitted until enable_provisioning=true and an AMI/key are supplied.
# See docs/cloud-deployment.md for the recommended minimal architecture.
