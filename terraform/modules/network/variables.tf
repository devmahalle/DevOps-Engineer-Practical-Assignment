variable "vpc_cidr" {
  description = "CIDR block for the VPC"
  type        = string
}

variable "project" {
  description = "Project name for resource tagging"
  type        = string
}

variable "environment" {
  description = "Environment name for resource tagging"
  type        = string
}

variable "owner" {
  description = "Owner of the resources"
  type        = string
}

variable "azs" {
  description = "Availability Zones to deploy subnets in"
  type        = list(string)
}
