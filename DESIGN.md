# Cost Janitor — Architecture & Design Document

This document outlines the architecture, extensibility, security, safety, and observability considerations for the Cost Janitor system.

---

## 1. Multi-Cloud Extensibility (AWS, GCP, Azure)

To prevent rewriting core reporting, deduplication, and alerting logic when adding support for Google Cloud Platform (GCP) or Microsoft Azure, the Cost Janitor utilizes the **Strategy Pattern**. The system abstracts cloud-specific SDK calls behind a unified interface.

### Module Boundaries & Interfaces

```mermaid
classDiagram
    class BaseScanner {
        <<abstract>>
        +scan_unattached_storage() List[Finding]
        +scan_stopped_compute() List[Finding]
        +scan_unused_ips() List[Finding]
        +scan_missing_tags() List[Finding]
    }
    class AWSScanner {
        -boto3_session
        +scan_unattached_storage()
        +scan_stopped_compute()
        +scan_unused_ips()
        +scan_missing_tags()
    }
    class GCPScanner {
        -google_client
        +scan_unattached_storage()
        +scan_stopped_compute()
        +scan_unused_ips()
        +scan_missing_tags()
    }
    class AzureScanner {
        -azure_credentials
        +scan_unattached_storage()
        +scan_stopped_compute()
        +scan_unused_ips()
        +scan_missing_tags()
    }
    class JanitorCore {
        -BaseScanner scanner
        +run_scan(dry_run, delete)
        +generate_reports()
    }
    JanitorCore --> BaseScanner
    BaseScanner <|-- AWSScanner
    BaseScanner <|-- GCPScanner
    BaseScanner <|-- AzureScanner
```

### Unified Finding Schema
Every scanner implementation returns a list of dictionaries mapping directly to our core schema:
* **Storage**: EBS (AWS), Persistent Disk (GCP), Managed Disk (Azure)
* **Compute**: EC2 (AWS), Compute Engine VM (GCP), Virtual Machine (Azure)
* **IP Addresses**: Elastic IP (AWS), Static External IP (GCP), Public IP (Azure)

---

## 2. IAM Permissions (Least-Privilege Policies)

To align with security best practices, the Cost Janitor operates under two distinct, restrictive IAM roles.

### A. Dry-Run / Read-Only Role
This role is used during regular scheduled CI runs to audit the account. It only has read permissions.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "EC2ReadOnlyCostAudit",
      "Effect": "Allow",
      "Action": [
        "ec2:DescribeVolumes",
        "ec2:DescribeInstances",
        "ec2:DescribeAddresses"
      ],
      "Resource": "*"
    },
    {
      "Sid": "S3ReadOnlyTagAudit",
      "Effect": "Allow",
      "Action": [
        "s3:ListAllMyBuckets",
        "s3:GetBucketTagging"
      ],
      "Resource": "*"
    }
  ]
}
```

### B. Delete / Cleanup Role
This role is assumed only during active remediation workflows. Notice that it does **not** include S3 deletion permissions (`s3:DeleteBucket`), because S3 tag violations are flagged for manual review and must never be auto-deleted.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "EC2DeleteCostRemediation",
      "Effect": "Allow",
      "Action": [
        "ec2:DescribeVolumes",
        "ec2:DescribeInstances",
        "ec2:DescribeAddresses",
        "ec2:DeleteVolume",
        "ec2:TerminateInstances",
        "ec2:ReleaseAddress"
      ],
      "Resource": "*"
    },
    {
      "Sid": "S3ReadOnlyTagAudit",
      "Effect": "Allow",
      "Action": [
        "s3:ListAllMyBuckets",
        "s3:GetBucketTagging"
      ],
      "Resource": "*"
    }
  ]
}
```

---

## 3. Safety Net & Failure Modes

Auto-deletion of cloud resources can cause catastrophic outages if not properly safeguarded. We address two primary failure modes:

### Failure Mode 1: Transient Storage Detachment
* **Scenario**: During a blue-green EC2 deployment or a stateful database migration, an EBS volume containing critical transactional data is detached from the old instance. If the Cost Janitor runs at that exact moment, it detects the volume as "available" (unattached) and deletes it, resulting in data loss.
* **Guardrails**:
  1. **Age Threshold Check**: Never auto-delete any unattached EBS volume that was created less than 48 hours ago (`age_days < 2`), protecting newly spun up or migrating volumes.
  2. **Snapshot-Before-Delete**: Implement an automated snapshot step (`ec2:CreateSnapshot`) immediately prior to executing any volume deletion, allowing recovery in the event of an accidental delete.
  3. **Protected Exclusions**: Enforce a strict bypass if the resource contains the tag `Protected=true`.

### Failure Mode 2: Stopped Disaster Recovery or Batch Compute Nodes
* **Scenario**: A critical disaster recovery (DR) EC2 instance or a quarterly financial reporting instance is kept stopped to save cost. Since it is stopped for more than 14 days, the janitor detects it and terminates it.
* **Guardrails**:
  1. **Strict Tag Whitelisting**: Check for exclusion tags such as `Protected=true`, `KeepAlive=true`, or `DR=true`.
  2. **Slack Approval Webhook**: Instead of immediately terminating stopped compute nodes, send a Slack interactive block with "Approve Termination" and "Snooze" buttons, which requires an engineering signature.
  3. **No Default Termination**: The `--delete` mode can be scoped to exclude compute terminations entirely (only deleting storage and releasing IPs), routing compute termination via manual approval.

---

## 4. Observability & Monitoring

The FinOps team monitors the hygiene and efficiency of our cloud environments using the following key performance indicators (KPIs) published to Amazon CloudWatch or Datadog:

| Metric Name | Source / Query | Dimension | Alert Threshold | Action / Impact |
|-------------|----------------|-----------|-----------------|-----------------|
| `FinOps/MonthlyWasteUSD` | JSON Report (`summary.estimated_monthly_waste_usd`) | Region, Environment | `> $200.00` | **P2 Alert**: High cost leak detected. Notify team leads. |
| `FinOps/OrphanCount` | JSON Report (`summary.total_orphans`) | ResourceType | `> 10` resources | **Warning Alert**: Clean-up backlog growing, check CI. |
| `FinOps/ProtectedOrphanCount` | Count of findings with `safe_to_auto_delete: false` | Region, Team | `> 5` resources | **Informational**: Slack alert to owners to manually clean. |
| `FinOps/JanitorExecutionError` | GHA Exit Code or script failure | WorkflowName | `== 1` (on script crash) | **P1 Alert**: Janitor pipeline is broken and not protecting costs. |

---

## 5. Conscious Omissions

This implementation focuses on demonstrating the core mechanics of resource identification, tag audit, and clean-up safety. To remain within the project's scope, we consciously omitted several production-grade systems:
1. **Dynamic Pricing Integration**: We use hardcoded pricing constants based on standard us-east-1 rates rather than querying the AWS Price List API. This leads to drift if regional prices vary or volume sizes scale differently.
2. **Stateful Warn-Before-Delete Lifecycle**: In production, resources should progress through stages (e.g., warned on Day 14, reminded on Day 18, and deleted on Day 21). This script evaluates rules instantaneously without local/database state tracking.
3. **Multi-Region Scanning**: The script is bounded to a single target region per run rather than executing a global account-wide crawl across all active AWS regions.
4. **Active Notification Channels**: The pipeline relies on PR comments and artifact uploads rather than publishing real-time alerts to Slack, MS Teams, or email distribution lists.
