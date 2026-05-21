# Walkthrough: Cost Hygiene & Automation Challenge

This document provides a walkthrough of the files and systems implemented to solve the Multi-Cloud Cost Hygiene & Automation challenge for NimbusKart.

---

## 1. Terraform Configuration (`/terraform`)

The infrastructure is split into a network module and root configuration:
- **`modules/network`**: Defines a VPC (`10.20.0.0/16`), an Internet Gateway, a public Route Table, two public subnets in different AZs (`us-east-1a`, `us-east-1b`), and associations.
- **`main.tf`**:
  - Configures the LocalStack provider pointing to `http://localhost:4566`.
  - Provisions a Security Group permitting HTTP (80) and HTTPS (443) from everywhere, and SSH (22) restricted to the internal VPC CIDR (`10.20.0.0/16`) to satisfy security requirements.
  - Spins up two `t3.micro` EC2 instances in the subnets.
  - Provisions an S3 logs bucket with versioning enabled and a lifecycle policy to expire non-current versions after 30 days.
  - Provisions an **unattached EBS volume** (`aws_ebs_volume.orphan`) and an **unassociated Elastic IP** (`aws_eip.orphan`) as demo cost-leak sources.
  - Appended required tags: `Project`, `Environment`, `Owner`, and `ManagedBy = "terraform"`.

---

## 2. Cost Janitor Script (`/janitor`)

The Python 3.10+ script (`janitor.py`) automates cost auditing and remediation:
- **Rule 1: Unattached EBS volumes**: Finds volumes in `available` state and estimates waste based on gp3 storage rates ($0.08/GB-month).
- **Rule 2: Stopped EC2 instances**: Finds instances stopped for more than N days (default: 14). It parses the timestamp of the stopped event from the `StateTransitionReason` metadata, falling back to `LaunchTime` if not found.
- **Rule 3: Unassociated Elastic IPs**: Finds static IPs with no associated instance and estimates waste at $0.005/hour.
- **Rule 4: Tag Compliance**: Scans instances, volumes, Elastic IPs, and S3 buckets for the presence of `Project`, `Environment`, and `Owner` tags. If any are missing, it flags them for review.

### Safety Features
- **Dry Run (Default)**: Runs scans, writes reports, and exits with a status code of `1` if orphans are found (ensuring CI highlights issues).
- **Delete Mode (`--delete`)**: Automatically terminates stopped EC2 instances, deletes unattached EBS volumes, and releases unassociated IPs.
- **Protected Flag**: If a resource contains the tag `Protected=true` (case-insensitive), the janitor skips its deletion during `--delete` runs.
- **Missing Tag Safety**: Resources that only violate tagging rules are never auto-deleted (their action is always `"review"`).

---

## 3. CI/CD Workflow (`/.github/workflows/cost-janitor.yml`)

The GitHub Actions pipeline automates verification on pull requests:
1. **LocalStack Service Container**: Runs the official LocalStack Docker container in the runner background.
2. **Readiness Check**: Loops until the LocalStack endpoint is fully initialized and responsive.
3. **Terraform Apply**: Runs `tflocal init` and `tflocal apply -auto-approve` inside `terraform/`.
4. **Dry-Run Scan**: Runs `python janitor.py --dry-run` to generate cost reports.
5. **Artifacts**: Uploads `report.json` and `report.md` as build artifacts.
6. **PR Comment**: Uses the GITHUB_TOKEN to comment the markdown summary back to the pull request. Set to `continue-on-error: true` so it runs green on forks where write tokens are unavailable.

---

## 4. How to Verify

### Run Automated Tests
From the root of the repository, execute:
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r janitor/requirements.txt
python3 -m unittest janitor/tests/test_janitor.py
```
This runs 9 mock-based tests covering all rules, tag compliance, age transition parsing, and safety exclusions.
