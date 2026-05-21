import unittest
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone, timedelta
from botocore.exceptions import ClientError


# Import target functions from janitor
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from janitor.janitor import (
    get_stopped_age_days,
    is_resource_protected,
    get_resource_tags,
    scan_unattached_ebs,
    scan_stopped_ec2,
    scan_unused_eips,
    scan_missing_tags,
    delete_resources
)

class TestCostJanitor(unittest.TestCase):

    def test_get_stopped_age_days_transition_reason(self):
        now = datetime(2026, 1, 15, 10, 0, 0, tzinfo=timezone.utc)
        
        # Test parsing valid transition reason with GMT timezone
        instance = {
            "StateTransitionReason": "User initiated (2026-01-01 10:00:00 GMT)",
            "LaunchTime": datetime(2026, 1, 14, 10, 0, 0, tzinfo=timezone.utc)
        }
        self.assertEqual(get_stopped_age_days(instance, now), 14)

        # Test parsing valid transition reason with UTC timezone
        instance = {
            "StateTransitionReason": "User initiated (2026-01-05 10:00:00 UTC)",
            "LaunchTime": datetime(2026, 1, 14, 10, 0, 0, tzinfo=timezone.utc)
        }
        self.assertEqual(get_stopped_age_days(instance, now), 10)

    def test_get_stopped_age_days_fallback_launch_time(self):
        now = datetime(2026, 1, 15, 10, 0, 0, tzinfo=timezone.utc)
        
        # Transition reason doesn't contain valid date
        instance = {
            "StateTransitionReason": "User initiated (not a date)",
            "LaunchTime": datetime(2026, 1, 10, 10, 0, 0, tzinfo=timezone.utc)
        }
        self.assertEqual(get_stopped_age_days(instance, now), 5)

        # No transition reason at all
        instance = {
            "LaunchTime": datetime(2026, 1, 8, 10, 0, 0, tzinfo=timezone.utc)
        }
        self.assertEqual(get_stopped_age_days(instance, now), 7)

    def test_is_resource_protected(self):
        # Protected is true
        self.assertTrue(is_resource_protected({"Project": "x", "Protected": "true"}))
        self.assertTrue(is_resource_protected({"Project": "x", "protected": "TRUE"}))
        
        # Protected is false or missing
        self.assertFalse(is_resource_protected({"Project": "x", "Protected": "false"}))
        self.assertFalse(is_resource_protected({"Project": "x", "Environment": "dev"}))
        self.assertFalse(is_resource_protected({}))

    def test_get_resource_tags(self):
        tags_list = [
            {"Key": "Project", "Value": "Nimbus"},
            {"Key": "Owner", "Value": "DevOps"}
        ]
        tags_dict = get_resource_tags(tags_list)
        
        self.assertEqual(tags_dict["Project"], "Nimbus")
        self.assertEqual(tags_dict["Owner"], "DevOps")
        self.assertIn("Environment", tags_dict)
        self.assertIsNone(tags_dict["Environment"])

    def test_scan_unattached_ebs(self):
        mock_ec2 = MagicMock()
        now = datetime(2026, 1, 15, 10, 0, 0, tzinfo=timezone.utc)
        create_time = now - timedelta(days=21)
        
        # Mock volumes API
        mock_ec2.describe_volumes.return_value = {
            "Volumes": [
                {
                    "VolumeId": "vol-abc123",
                    "Size": 100,
                    "CreateTime": create_time,
                    "Tags": [
                        {"Key": "Project", "Value": "Nimbus"},
                        {"Key": "Environment", "Value": "Dev"}
                    ]
                }
            ]
        }
        
        findings = scan_unattached_ebs(mock_ec2, now)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["resource_id"], "vol-abc123")
        self.assertEqual(findings[0]["resource_type"], "ebs_volume")
        self.assertEqual(findings[0]["reason"], "unattached")
        self.assertEqual(findings[0]["age_days"], 21)
        self.assertEqual(findings[0]["estimated_monthly_cost_usd"], 8.00) # 100 * 0.08
        self.assertEqual(findings[0]["tags"]["Project"], "Nimbus")
        self.assertEqual(findings[0]["tags"]["Environment"], "Dev")
        self.assertIsNone(findings[0]["tags"]["Owner"])
        self.assertTrue(findings[0]["safe_to_auto_delete"])

    def test_scan_stopped_ec2(self):
        mock_ec2 = MagicMock()
        now = datetime(2026, 1, 15, 10, 0, 0, tzinfo=timezone.utc)
        
        # Mock describe instances
        mock_ec2.describe_instances.return_value = {
            "Reservations": [
                {
                    "Instances": [
                        {
                            "InstanceId": "i-stopped1",
                            "LaunchTime": now - timedelta(days=20),
                            "StateTransitionReason": "User initiated (2026-01-01 10:00:00 GMT)",
                            "Tags": [
                                {"Key": "Project", "Value": "Nimbus"},
                                {"Key": "Environment", "Value": "Dev"},
                                {"Key": "Owner", "Value": "DevOps"},
                                {"Key": "Protected", "Value": "true"}
                            ]
                        },
                        {
                            "InstanceId": "i-stopped2",
                            "LaunchTime": now - timedelta(days=5),
                            "StateTransitionReason": "User initiated (2026-01-10 10:00:00 GMT)",
                            "Tags": []
                        }
                    ]
                }
            ]
        }
        
        # Using 14 days threshold. Only i-stopped1 (14 days stopped) should be found.
        findings = scan_stopped_ec2(mock_ec2, now, stopped_days_threshold=14)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["resource_id"], "i-stopped1")
        self.assertEqual(findings[0]["age_days"], 14)
        self.assertFalse(findings[0]["safe_to_auto_delete"]) # Protected=true

    def test_scan_unused_eips(self):
        mock_ec2 = MagicMock()
        now = datetime(2026, 1, 15, 10, 0, 0, tzinfo=timezone.utc)
        
        # One associated (not orphan), one unassociated (orphan)
        mock_ec2.describe_addresses.return_value = {
            "Addresses": [
                {
                    "PublicIp": "1.2.3.4",
                    "AllocationId": "eipalloc-1",
                    "AssociationId": "eipassoc-1",
                    "InstanceId": "i-12345"
                },
                {
                    "PublicIp": "5.6.7.8",
                    "AllocationId": "eipalloc-2",
                    "Tags": [
                        {"Key": "Project", "Value": "Nimbus"},
                        {"Key": "Environment", "Value": "Dev"},
                        {"Key": "Owner", "Value": "DevOps"}
                    ]
                }
            ]
        }
        
        findings = scan_unused_eips(mock_ec2, now)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["resource_id"], "eipalloc-2")
        self.assertEqual(findings[0]["resource_type"], "elastic_ip")
        self.assertEqual(findings[0]["reason"], "unattached")
        self.assertEqual(findings[0]["estimated_monthly_cost_usd"], 3.60) # 0.005 * 24 * 30
        self.assertTrue(findings[0]["safe_to_auto_delete"])

    def test_scan_missing_tags(self):
        mock_ec2 = MagicMock()
        mock_s3 = MagicMock()
        now = datetime(2026, 1, 15, 10, 0, 0, tzinfo=timezone.utc)
        
        # Mock EBS volume with missing tags
        mock_ec2.describe_volumes.return_value = {
            "Volumes": [
                {
                    "VolumeId": "vol-notags",
                    "CreateTime": now - timedelta(days=2),
                    "Tags": [{"Key": "Project", "Value": "Nimbus"}] # Environment and Owner missing
                }
            ]
        }
        # Mock EC2 instances
        mock_ec2.describe_instances.return_value = {"Reservations": []}
        # Mock EIPs
        mock_ec2.describe_addresses.return_value = {"Addresses": []}
        # Mock S3 Buckets
        mock_s3.list_buckets.return_value = {
            "Buckets": [
                {
                    "Name": "bucket-notags",
                    "CreationDate": now - timedelta(days=5)
                }
            ]
        }
        error_response = {"Error": {"Code": "NoSuchTagSet", "Message": "The TagSet does not exist"}}
        mock_s3.get_bucket_tagging.side_effect = ClientError(error_response, "GetBucketTagging")
        
        findings = scan_missing_tags(mock_ec2, mock_s3, now)
        self.assertEqual(len(findings), 2)
        
        types = [f["resource_type"] for f in findings]
        self.assertIn("ebs_volume", types)
        self.assertIn("s3_bucket", types)
        
        vol_finding = next(f for f in findings if f["resource_type"] == "ebs_volume")
        self.assertEqual(vol_finding["resource_id"], "vol-notags")
        self.assertIn("missing_tags", vol_finding["reason"])
        self.assertIn("Environment", vol_finding["reason"])
        self.assertIn("Owner", vol_finding["reason"])
        self.assertFalse(vol_finding["safe_to_auto_delete"])

    def test_delete_resources_safety_guard(self):
        mock_ec2 = MagicMock()
        
        findings = [
            {
                "resource_id": "vol-delete-me",
                "resource_type": "ebs_volume",
                "suggested_action": "delete",
                "safe_to_auto_delete": True
            },
            {
                "resource_id": "vol-keep-me",
                "resource_type": "ebs_volume",
                "suggested_action": "delete",
                "safe_to_auto_delete": False # Protected
            },
            {
                "resource_id": "eip-release-me",
                "resource_type": "elastic_ip",
                "suggested_action": "release",
                "safe_to_auto_delete": True
            }
        ]
        
        deleted = delete_resources(mock_ec2, findings)
        
        # Verify calls
        mock_ec2.delete_volume.assert_called_once_with(VolumeId="vol-delete-me")
        mock_ec2.release_address.assert_called_once_with(AllocationId="eip-release-me")
        
        self.assertEqual(len(deleted), 2)
        self.assertIn("vol-delete-me", deleted)
        self.assertIn("eip-release-me", deleted)
        self.assertNotIn("vol-keep-me", deleted)

if __name__ == "__main__":
    unittest.main()
