#!/usr/bin/env python3
import os
import re
import json
import argparse
from datetime import datetime, timezone
import boto3
from botocore.exceptions import ClientError


try:
    from .constants import EBS_GP3_PER_GB_MONTH, EIP_IDLE_PER_HOUR
except ImportError:
    from constants import EBS_GP3_PER_GB_MONTH, EIP_IDLE_PER_HOUR

REQUIRED_TAGS = ["Project", "Environment", "Owner"]

def get_stopped_age_days(instance, now=None):
    """
    Tries to parse the transition time from StateTransitionReason.
    Falls back to LaunchTime if transition reason is not parseable.
    """
    if now is None:
        now = datetime.now(timezone.utc)
    
    reason = instance.get("StateTransitionReason", "")
    # Standard format: "User initiated (YYYY-MM-DD HH:MM:SS GMT)"
    match = re.search(r"\(([^)]+)\)", reason)
    if match:
        time_str = match.group(1)
        # Try a few common formats
        for fmt in ("%Y-%m-%d %H:%M:%S %Z", "%Y-%m-%d %H:%M:%S GMT", "%Y-%m-%d %H:%M:%S UTC"):
            try:
                dt = datetime.strptime(time_str, fmt).replace(tzinfo=timezone.utc)
                return (now - dt).days
            except ValueError:
                continue
                
    # Fallback to LaunchTime if transition reason timestamp not found
    launch_time = instance.get("LaunchTime")
    if launch_time:
        return (now - launch_time).days
    return 0

def is_resource_protected(tags_dict):
    """Checks case-insensitively if Protected=true tag is present."""
    for k, v in tags_dict.items():
        if k.lower() == "protected" and v and v.lower() == "true":
            return True
    return False

def get_resource_tags(tags_list):
    """
    Converts list of tags to dictionary and ensures all REQUIRED_TAGS
    are present (as None if missing).
    """
    tags_dict = {t["Key"]: t["Value"] for t in tags_list}
    for tag in REQUIRED_TAGS:
        if tag not in tags_dict:
            tags_dict[tag] = None
    return tags_dict

def scan_unattached_ebs(ec2, now):
    findings = []
    try:
        volumes = ec2.describe_volumes(
            Filters=[{"Name": "status", "Values": ["available"]}]
        ).get("Volumes", [])
        for vol in volumes:
            tags = get_resource_tags(vol.get("Tags", []))
            age_days = (now - vol["CreateTime"]).days
            is_protected = is_resource_protected(tags)
            
            findings.append({
                "resource_id": vol["VolumeId"],
                "resource_type": "ebs_volume",
                "reason": "unattached",
                "age_days": age_days,
                "estimated_monthly_cost_usd": float(round(vol["Size"] * EBS_GP3_PER_GB_MONTH, 2)),
                "tags": tags,
                "suggested_action": "delete",
                "safe_to_auto_delete": not is_protected
            })
    except Exception as e:
        print(f"Error scanning EBS volumes: {e}")
    return findings

def scan_stopped_ec2(ec2, now, stopped_days_threshold):
    findings = []
    try:
        instances = ec2.describe_instances(
            Filters=[{"Name": "instance-state-name", "Values": ["stopped"]}]
        ).get("Reservations", [])
        for reservation in instances:
            for inst in reservation.get("Instances", []):
                tags = get_resource_tags(inst.get("Tags", []))
                age_days = get_stopped_age_days(inst, now)
                
                if age_days >= stopped_days_threshold:
                    is_protected = is_resource_protected(tags)
                    findings.append({
                        "resource_id": inst["InstanceId"],
                        "resource_type": "ec2_instance",
                        "reason": f"stopped_{stopped_days_threshold}_days",
                        "age_days": age_days,
                        "estimated_monthly_cost_usd": 0.0, # Stopped compute has $0 cost (EBS volume is separate)
                        "tags": tags,
                        "suggested_action": "delete",
                        "safe_to_auto_delete": not is_protected
                    })
    except Exception as e:
        print(f"Error scanning EC2 instances: {e}")
    return findings

def scan_unused_eips(ec2, now):
    findings = []
    try:
        addresses = ec2.describe_addresses().get("Addresses", [])
        for addr in addresses:
            if not addr.get("AssociationId") and not addr.get("InstanceId"):
                tags = get_resource_tags(addr.get("Tags", []))
                is_protected = is_resource_protected(tags)
                findings.append({
                    "resource_id": addr.get("AllocationId", addr.get("PublicIp")),
                    "resource_type": "elastic_ip",
                    "reason": "unattached",
                    "age_days": 0, # Cannot retrieve IP allocation date easily via SDK
                    "estimated_monthly_cost_usd": float(round(EIP_IDLE_PER_HOUR * 24 * 30, 2)),
                    "tags": tags,
                    "suggested_action": "release",
                    "safe_to_auto_delete": not is_protected
                })
    except Exception as e:
        print(f"Error scanning Elastic IPs: {e}")
    return findings

def scan_missing_tags(ec2, s3, now):
    findings = []
    
    # 1. EBS Volumes
    try:
        volumes = ec2.describe_volumes().get("Volumes", [])
        for vol in volumes:
            tags = get_resource_tags(vol.get("Tags", []))
            missing = [t for t in REQUIRED_TAGS if tags[t] is None]
            if missing:
                age_days = (now - vol["CreateTime"]).days
                findings.append({
                    "resource_id": vol["VolumeId"],
                    "resource_type": "ebs_volume",
                    "reason": f"missing_tags: {','.join(missing)}",
                    "age_days": age_days,
                    "estimated_monthly_cost_usd": 0.0, # Set to 0 to avoid double counting cost of the resource itself
                    "tags": tags,
                    "suggested_action": "review",
                    "safe_to_auto_delete": False
                })
    except Exception as e:
        print(f"Error scanning EBS volumes for tags: {e}")

    # 2. EC2 Instances
    try:
        reservations = ec2.describe_instances().get("Reservations", [])
        for res in reservations:
            for inst in res.get("Instances", []):
                # Ignore terminated instances
                if inst["State"]["Name"] == "terminated":
                    continue
                tags = get_resource_tags(inst.get("Tags", []))
                missing = [t for t in REQUIRED_TAGS if tags[t] is None]
                if missing:
                    age_days = (now - inst["LaunchTime"]).days
                    findings.append({
                        "resource_id": inst["InstanceId"],
                        "resource_type": "ec2_instance",
                        "reason": f"missing_tags: {','.join(missing)}",
                        "age_days": age_days,
                        "estimated_monthly_cost_usd": 0.0,
                        "tags": tags,
                        "suggested_action": "review",
                        "safe_to_auto_delete": False
                    })
    except Exception as e:
        print(f"Error scanning EC2 instances for tags: {e}")

    # 3. Elastic IPs
    try:
        addresses = ec2.describe_addresses().get("Addresses", [])
        for addr in addresses:
            tags = get_resource_tags(addr.get("Tags", []))
            missing = [t for t in REQUIRED_TAGS if tags[t] is None]
            if missing:
                findings.append({
                    "resource_id": addr.get("AllocationId", addr.get("PublicIp")),
                    "resource_type": "elastic_ip",
                    "reason": f"missing_tags: {','.join(missing)}",
                    "age_days": 0,
                    "estimated_monthly_cost_usd": 0.0,
                    "tags": tags,
                    "suggested_action": "review",
                    "safe_to_auto_delete": False
                })
    except Exception as e:
        print(f"Error scanning Elastic IPs for tags: {e}")

    # 4. S3 Buckets
    try:
        buckets = s3.list_buckets().get("Buckets", [])
        for bucket in buckets:
            bucket_name = bucket["Name"]
            tags_list = []
            try:
                tags_list = s3.get_bucket_tagging(Bucket=bucket_name).get("TagSet", [])
            except ClientError as e:
                # NoSuchTagSet is standard code for untagged buckets
                if e.response["Error"]["Code"] not in ["NoSuchTagSet", "404", "MethodNotAllowed"]:
                    raise
            
            tags = get_resource_tags(tags_list)
            missing = [t for t in REQUIRED_TAGS if tags[t] is None]
            if missing:
                age_days = (now - bucket["CreationDate"]).days
                findings.append({
                    "resource_id": bucket_name,
                    "resource_type": "s3_bucket",
                    "reason": f"missing_tags: {','.join(missing)}",
                    "age_days": age_days,
                    "estimated_monthly_cost_usd": 0.0,
                    "tags": tags,
                    "suggested_action": "review",
                    "safe_to_auto_delete": False
                })
    except Exception as e:
        print(f"Error scanning S3 buckets for tags: {e}")

    return findings

def delete_resources(ec2, findings):
    deleted_ids = []
    for f in findings:
        r_id = f["resource_id"]
        r_type = f["resource_type"]
        action = f["suggested_action"]
        safe_delete = f["safe_to_auto_delete"]

        if not safe_delete:
            print(f"[SKIP] Resource {r_id} ({r_type}) is protected or requires manual review.")
            continue

        try:
            if r_type == "ebs_volume" and action == "delete":
                print(f"[DELETE] Deleting unattached EBS volume: {r_id}")
                ec2.delete_volume(VolumeId=r_id)
                deleted_ids.append(r_id)
            elif r_type == "ec2_instance" and action == "delete":
                print(f"[TERMINATE] Terminating stopped EC2 instance: {r_id}")
                ec2.terminate_instances(InstanceIds=[r_id])
                deleted_ids.append(r_id)
            elif r_type == "elastic_ip" and action == "release":
                print(f"[RELEASE] Releasing unassociated Elastic IP: {r_id}")
                ec2.release_address(AllocationId=r_id)
                deleted_ids.append(r_id)
        except Exception as e:
            print(f"[ERROR] Failed to clean up resource {r_id} ({r_type}): {e}")
            
    return deleted_ids

def main():
    parser = argparse.ArgumentParser(description="Multi-Cloud Cost Hygiene Janitor Script")
    parser.add_argument("--dry-run", action="store_true", dest="dry_run", default=None,
                        help="Perform dry run scan without deleting (default)")
    parser.add_argument("--delete", action="store_true", dest="delete", default=False,
                        help="Delete or release orphaned resources that are not protected")
    parser.add_argument("--stopped-days", type=int, default=14,
                        help="Number of days an EC2 instance must be stopped to be orphaned (default: 14)")
    parser.add_argument("--endpoint-url", default=os.getenv("AWS_ENDPOINT_URL", "http://localhost:4566"),
                        help="AWS endpoint URL (default: http://localhost:4566, leave empty for real AWS)")
    parser.add_argument("--region", default=os.getenv("AWS_DEFAULT_REGION", "us-east-1"),
                        help="AWS region (default: us-east-1)")
    parser.add_argument("--output-dir", default=".",
                        help="Directory to save report.json and report.md (default: current directory)")
    args = parser.parse_args()

    # Determine if dry-run. If --delete is True, dry_run is False unless explicitly requested.
    dry_run = True
    if args.delete:
        dry_run = False
    if args.dry_run is not None:
        dry_run = args.dry_run

    print("--------------------------------------------------")
    print(f"Starting Cost Janitor scan (dry-run: {dry_run})")
    print(f"Config: region={args.region}, stopped-days={args.stopped_days}, endpoint={args.endpoint_url}")
    print("--------------------------------------------------")

    # Client configuration
    client_kwargs = {"region_name": args.region}
    if args.endpoint_url:
        client_kwargs["endpoint_url"] = args.endpoint_url
        client_kwargs["aws_access_key_id"] = "test"
        client_kwargs["aws_secret_access_key"] = "test"

    ec2 = boto3.client("ec2", **client_kwargs)
    s3 = boto3.client("s3", **client_kwargs)

    # Fetch AWS Account ID
    account_id = "000000000000"
    try:
        sts = boto3.client("sts", **client_kwargs)
        account_id = sts.get_caller_identity()["Account"]
    except Exception:
        pass

    now = datetime.now(timezone.utc)
    scan_timestamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    # Scans
    findings = []
    findings += scan_unattached_ebs(ec2, now)
    findings += scan_stopped_ec2(ec2, now, args.stopped_days)
    findings += scan_unused_eips(ec2, now)
    findings += scan_missing_tags(ec2, s3, now)

    # Deduplicate findings by resource_id and reason
    unique_findings = []
    seen = set()
    for f in findings:
        key = f"{f['resource_id']}-{f['reason']}"
        if key not in seen:
            seen.add(key)
            unique_findings.append(f)
    findings = unique_findings

    # Calculate summary
    total_orphans = len(findings)
    estimated_monthly_waste_usd = float(round(sum(f["estimated_monthly_cost_usd"] for f in findings), 2))

    report = {
        "scan_timestamp": scan_timestamp,
        "account_id": account_id,
        "region": args.region,
        "summary": {
            "total_orphans": total_orphans,
            "estimated_monthly_waste_usd": estimated_monthly_waste_usd
        },
        "findings": findings
    }

    # Perform deletion if in delete mode
    deleted_ids = []
    if not dry_run:
        deleted_ids = delete_resources(ec2, findings)
        print(f"Successfully cleaned up {len(deleted_ids)} resources.")

    # Write files
    os.makedirs(args.output_dir, exist_ok=True)
    report_json_path = os.path.join(args.output_dir, "report.json")
    report_md_path = os.path.join(args.output_dir, "report.md")

    with open(report_json_path, "w") as f:
        json.dump(report, f, indent=2)

    with open(report_md_path, "w") as f:
        f.write("## Cost Janitor Report\n\n")
        f.write(f"**Scan Timestamp:** {scan_timestamp} UTC  \n")
        f.write(f"**AWS Account ID:** {account_id}  \n")
        f.write(f"**AWS Region:** {args.region}  \n")
        f.write(f"**Total Orphans/Issues Found:** {total_orphans}  \n")
        f.write(f"**Estimated Monthly Waste:** ${estimated_monthly_waste_usd:.2f}  \n")
        if not dry_run:
            f.write(f"**Action Taken:** Cleaned up {len(deleted_ids)} resources  \n")
        f.write("\n")

        if findings:
            f.write("| Resource ID | Resource Type | Reason | Age (Days) | Est. Monthly Cost | Action | Safe to Auto-Delete? |\n")
            f.write("|-------------|---------------|--------|------------|-------------------|--------|----------------------|\n")
            for item in findings:
                safe_str = "✅ Yes" if item["safe_to_auto_delete"] else "❌ No (Protected/Review)"
                cost_str = f"${item['estimated_monthly_cost_usd']:.2f}"
                f.write(f"| `{item['resource_id']}` | {item['resource_type']} | {item['reason']} | {item['age_days']} | {cost_str} | {item['suggested_action']} | {safe_str} |\n")
        else:
            f.write("🎉 No cost leaks or tagging issues detected in this environment!\n")

    print(f"\n--- Cost Janitor Scan Complete ---")
    print(f"Total Findings Found: {total_orphans}")
    print(f"Estimated Monthly Waste: ${estimated_monthly_waste_usd:.2f}")
    print(f"Detailed reports saved to: {report_json_path} and {report_md_path}")
    print(f"-----------------------------------\n")

    # Exiting with status 1 if orphans are found in dry-run mode
    if dry_run and total_orphans > 0:
        print("ALERT: Cost leaks or tagging issues detected. Exiting with non-zero status.")
        exit(1)
    
    exit(0)

if __name__ == "__main__":
    main()
