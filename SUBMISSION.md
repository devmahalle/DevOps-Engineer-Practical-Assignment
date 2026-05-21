# Submission — DevOps Engineer Assignment

**Candidate name:** Dev Mahalle
**Email:** devmahalle2@gmial.com
**Date submitted:** May 21, 2026

## Deliverables checklist
- [x] Part A: Terraform code under /terraform applies cleanly on LocalStack
- [x] Part A: terraform validate and terraform fmt -check both pass
- [x] Part B: Janitor script runs in --dry-run mode and produces report.json
- [x] Part B: GitHub Actions workflow runs green on a fresh PR
- [x] Part B: --delete mode respects Protected=true tag
- [x] Part C: DESIGN.md is present and within 2 pages
- [x] Walkthrough video link below is accessible

## Walkthrough video
Link: https://drive.google.com/file/d/1Y6MnfMoBwwuHnENs7-y0N4RIgnAtY_Bg/view?usp=sharing

## Sample report
Path: samples/report.example.json

## Known limitations
1. **Static Pricing Estimates**: The script uses hardcoded pricing constants from `janitor/constants.py` rather than calling the live AWS Price List API. This may lead to slight cost estimation drift if AWS updates its rates.
2. **Single-Region Scanning**: The scanner runs on a single AWS region configured at execution. In production, a global scanner covering all regions would be required.
3. **No Elastic IP Allocation Date**: Because AWS does not return the creation/allocation timestamp in the `describe_addresses` API, EIP age is defaulted to 0 days.
4. **State Transition Reason Parsing**: We parse the timestamp from `StateTransitionReason` to determine how long an instance has been stopped. While robust, this is based on AWS's current string format and might drift if AWS changes the format.

