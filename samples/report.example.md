## Cost Janitor Report

**Scan Timestamp:** 2026-01-15T10:00:00Z UTC  
**AWS Account ID:** 000000000000  
**AWS Region:** us-east-1  
**Total Orphans/Issues Found:** 3  
**Estimated Monthly Waste:** $11.60  

| Resource ID | Resource Type | Reason | Age (Days) | Est. Monthly Cost | Action | Safe to Auto-Delete? |
|-------------|---------------|--------|------------|-------------------|--------|----------------------|
| `vol-abc12345` | ebs_volume | unattached | 21 | $8.00 | delete | ✅ Yes |
| `eipalloc-01234567` | elastic_ip | unattached | 0 | $3.60 | release | ✅ Yes |
| `i-0987654321fedcba0` | ec2_instance | missing_tags: Owner | 5 | $0.00 | review | ❌ No (Protected/Review) |
