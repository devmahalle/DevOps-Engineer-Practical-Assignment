# Pricing Constants for AWS Cost Janitor
# Cites pricing sources as of 2026

# Source: https://aws.amazon.com/ebs/pricing/
# GP3 storage price is $0.08 per GB-month in the us-east-1 region.
EBS_GP3_PER_GB_MONTH = 0.08

# Source: https://aws.amazon.com/ec2/pricing/on-demand/
# Under "Additional IP Address Pricing":
# "An Elastic IP address that is allocated but not associated with a running instance is charged $0.005 per hour."
EIP_IDLE_PER_HOUR = 0.005
