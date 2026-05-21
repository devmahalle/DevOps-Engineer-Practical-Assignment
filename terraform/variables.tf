variable "region" {
  description = "AWS Region"
  type        = string
  default     = "us-east-1"
}

variable "vpc_cidr" {
  description = "CIDR block for the VPC"
  type        = string
  default     = "10.20.0.0/16"
}

variable "project" {
  description = "Project name for resource tagging"
  type        = string
  default     = "nimbuskart-hygiene"
}

variable "environment" {
  description = "Environment name"
  type        = string
  default     = "dev"
}

variable "owner" {
  description = "Owner of the resources"
  type        = string
  default     = "finops"
}

variable "azs" {
  description = "Availability Zones"
  type        = list(string)
  default     = ["us-east-1a", "us-east-1b"]
}

variable "ssh_cidr" {
  description = "CIDR block allowed to SSH into instances. Defaulting to a safe internal CIDR to avoid exposing SSH to the public internet."
  type        = string
  default     = "10.20.0.0/16" # Safe deviation: restricted to internal VPC range instead of unsafe 0.0.0.0/0
}
