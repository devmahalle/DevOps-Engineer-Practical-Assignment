## Cost Janitor Report

**Scan Timestamp:** 2026-05-21T09:21:53Z UTC  
**AWS Account ID:** 000000000000  
**AWS Region:** us-east-1  
**Total Orphans/Issues Found:** 4  
**Estimated Monthly Waste:** $4.40  
**Action Taken:** Cleaned up 2 resources  

| Resource ID | Resource Type | Reason | Age (Days) | Est. Monthly Cost | Action | Safe to Auto-Delete? |
|-------------|---------------|--------|------------|-------------------|--------|----------------------|
| `vol-535c0a67` | ebs_volume | unattached | 0 | $0.80 | delete | ✅ Yes |
| `eipalloc-4de4395f` | elastic_ip | unattached | 0 | $3.60 | release | ✅ Yes |
| `vol-9834070c` | ebs_volume | missing_tags: Project,Environment,Owner | 0 | $0.00 | review | ❌ No (Protected/Review) |
| `vol-b6e4caba` | ebs_volume | missing_tags: Project,Environment,Owner | 0 | $0.00 | review | ❌ No (Protected/Review) |
