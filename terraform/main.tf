provider "aws" {
  region                      = var.region
  access_key                  = "test"
  secret_key                  = "test"
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
  s3_use_path_style           = true

  endpoints {
    ec2 = "http://localhost:4566"
    s3  = "http://localhost:4566"
  }
}

module "network" {
  source      = "./modules/network"
  vpc_cidr    = var.vpc_cidr
  project     = var.project
  environment = var.environment
  owner       = var.owner
  azs         = var.azs
}

# Security group — port 80/443 open to all, port 22 restricted
resource "aws_security_group" "web" {
  name        = "${var.project}-web-sg"
  description = "Security group for web instances and SSH"
  vpc_id      = module.network.vpc_id

  ingress {
    description      = "HTTP from all"
    from_port        = 80
    to_port          = 80
    protocol         = "tcp"
    cidr_blocks      = ["0.0.0.0/0"]
    ipv6_cidr_blocks = ["::/0"]
  }

  ingress {
    description      = "HTTPS from all"
    from_port        = 443
    to_port          = 443
    protocol         = "tcp"
    cidr_blocks      = ["0.0.0.0/0"]
    ipv6_cidr_blocks = ["::/0"]
  }

  ingress {
    description = "SSH from configurable source"
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = [var.ssh_cidr] # Secure CIDR restriction (deviated from unsafe 0.0.0.0/0)
  }

  egress {
    description      = "Allow all outbound"
    from_port        = 0
    to_port          = 0
    protocol         = "-1"
    cidr_blocks      = ["0.0.0.0/0"]
    ipv6_cidr_blocks = ["::/0"]
  }

  tags = {
    Name        = "${var.project}-web-sg"
    Project     = var.project
    Environment = var.environment
    Owner       = var.owner
    ManagedBy   = "terraform"
  }
}

# Two EC2 instances tagged as web tier
resource "aws_instance" "web" {
  count         = 2
  ami           = "ami-00000000" # LocalStack accepts any AMI
  instance_type = "t3.micro"
  subnet_id     = module.network.subnet_ids[count.index]

  vpc_security_group_ids = [aws_security_group.web.id]

  tags = {
    Name        = "${var.project}-web-${count.index}"
    Project     = var.project
    Environment = var.environment
    Owner       = var.owner
    ManagedBy   = "terraform"
    Tier        = "web"
  }
}

# S3 bucket with versioning and lifecycle configuration
resource "aws_s3_bucket" "logs" {
  bucket        = "${var.project}-logs-${var.environment}"
  force_destroy = true

  lifecycle_rule {
    id      = "expire-noncurrent-versions"
    enabled = true

    noncurrent_version_expiration {
      days = 30
    }
  }

  tags = {
    Name        = "${var.project}-logs"
    Project     = var.project
    Environment = var.environment
    Owner       = var.owner
    ManagedBy   = "terraform"
  }
}

resource "aws_s3_bucket_versioning" "logs" {
  bucket = aws_s3_bucket.logs.id
  versioning_configuration {
    status = "Enabled"
  }
}

# EBS volume intentionally left unattached
resource "aws_ebs_volume" "orphan" {
  availability_zone = var.azs[0]
  size              = 10
  type              = "gp3"

  tags = {
    Name        = "${var.project}-orphan-vol"
    Project     = var.project
    Environment = var.environment
    Owner       = var.owner
    ManagedBy   = "terraform"
  }
}

# Elastic IP intentionally left unassociated (for cost leak detection demo)
resource "aws_eip" "orphan" {
  domain = "vpc"

  tags = {
    Name        = "${var.project}-orphan-eip"
    Project     = var.project
    Environment = var.environment
    Owner       = var.owner
    ManagedBy   = "terraform"
  }
}
