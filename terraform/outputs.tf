output "vpc_id" {
  description = "The ID of the VPC"
  value       = module.network.vpc_id
}

output "subnet_ids" {
  description = "The IDs of the subnets"
  value       = module.network.subnet_ids
}

output "security_group_id" {
  description = "The ID of the security group"
  value       = aws_security_group.web.id
}

output "ec2_instance_ids" {
  description = "The IDs of the EC2 instances"
  value       = aws_instance.web[*].id
}

output "orphan_volume_id" {
  description = "The ID of the unattached EBS volume"
  value       = aws_ebs_volume.orphan.id
}

output "orphan_eip_id" {
  description = "The ID of the unassociated EIP"
  value       = aws_eip.orphan.id
}
