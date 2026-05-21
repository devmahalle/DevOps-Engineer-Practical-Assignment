# AWS Cost Janitor & Infrastructure

This repository contains the Terraform infrastructure and the Python Cost Janitor script for NimbusKart. It automatically identifies and cleans up orphaned cloud resources to maintain cost hygiene and governance.

## Overview
The Cost Janitor is a utility designed to inspect AWS environments (simulated locally using LocalStack) and find resource waste:
* **Unattached EBS Volumes**: Disks in `available` state incurring storage fees without serving compute.
* **Stopped EC2 Instances**: Instances that have been stopped for longer than a configurable threshold (default: 14 days).
* **Unassociated Elastic IPs**: Allocated static public IP addresses not bound to any running resource.
* **Tag Compliance Violations**: Resources missing required project tags (`Project`, `Environment`, `Owner`), which prevents accurate cost allocation and resource tracking.

## How to run locally

### Prerequisites
1. **Docker**: Ensure Docker is installed and running.
2. **Python 3.10+**: Standard Python interpreter.
3. **Terraform**: HashiCorp Terraform CLI installed.

### Step 1: Start LocalStack
Launch the local AWS emulator using Docker:
```bash
docker run --rm -d -p 4566:4566 --name localstack localstack/localstack:latest
```

### Step 2: Initialize & Apply Terraform
Navigate to the `terraform/` directory and deploy the infrastructure using `tflocal` (Terraform wrapper for LocalStack):
```bash
# Install terraform-local and awscli-local if not already installed
pip install terraform-local awscli-local

# Initialize and apply
cd terraform
tflocal init
tflocal apply -auto-approve
cd ..
```

### Step 3: Run the Janitor Script
Create a Python virtual environment, install the requirements, and execute the janitor script:
```bash
# Setup virtual environment
python3 -m venv venv
source venv/bin/activate
pip install -r janitor/requirements.txt

# Run in Dry-Run mode (default)
cd janitor
python janitor.py --dry-run

# Run in Delete mode (remediates orphans, respects Protected tag)
python janitor.py --delete
```
This produces `report.json` and `report.md` in the directory from which it is executed.

### Step 4: Run Unit Tests
To verify the scanning and deletion logic offline with mock tests:
```bash
python -m unittest tests/test_janitor.py
```

## Architecture
The system is built of three primary layers:
1. **Terraform Layer (`/terraform`)**: Sets up a VPC network, two web tier EC2 instances, a versioned S3 bucket with a 30-day lifecycle expiration rule, and intentionally creates an unattached EBS volume and an unassociated Elastic IP as "cost orphans."
2. **Python Layer (`/janitor`)**: A boto3 client application that queries the AWS APIs for EC2 instances, volumes, Elastic IPs, and S3 tagging, matches them against governance rules, outputs a standard JSON report schema, and performs safe deletions.
3. **CI/CD Pipeline (`/.github/workflows`)**: A GitHub Actions workflow that provisions LocalStack as a service container, runs the Terraform deployment, executes the Janitor script in dry-run mode, uploads outputs as build artifacts, and comments findings back to pull requests.

## Decisions & deviations
* **Port 22 SSH Ingress Restriction (Deviation)**: The assignment specification notes a default of `0.0.0.0/0` for SSH. Opening SSH to the entire internet is a major security vulnerability flagged by security scanners. We deviated by changing the default `ssh_cidr` to `"10.20.0.0/16"` (the internal VPC range). This restricts SSH access to only the private network. Teams can configure their corporate CIDR at deploy-time using the `ssh_cidr` variable.
* **Separation of Network Module**: Network configuration (VPC, internet gateways, subnets, route tables) is fully encapsulated within `modules/network` to avoid a flat `main.tf` antipattern.
* **EIP Orphan Demo Resource**: In addition to the unattached EBS volume, we created an unassociated Elastic IP (`aws_eip.orphan`) in the Terraform stack to demonstrate that the janitor successfully detects unused Elastic IP costs.
* **S3 Tag Audit**: S3 buckets are audited for missing tags, but are excluded from auto-deletion because S3 contains persistent company data where auto-deletion poses a high data loss risk.

## Trade-offs
* **Static Pricing Data**: The janitor uses static pricing constants in `janitor/constants.py` ($0.08/GB-month for gp3 and $0.005/hour for EIP). This avoids the API overhead and permission requirements of calling the AWS Price List service but means regional cost variations or AWS pricing updates must be maintained manually.
* **State Transition Reason Parsing**: We parse the `StateTransitionReason` string to extract the timestamp when an instance was stopped. Since this format is not officially documented as a guaranteed stable API parameter by AWS (which historically had a format change), we implemented a robust regex parser with a fallback to `LaunchTime`.
* **Resource Age for Elastic IPs**: AWS `describe_addresses` does not expose an allocation timestamp. As a trade-off, EIP findings default to an age of `0` days, and we assume they are safe to release if they are not associated with any resource.
