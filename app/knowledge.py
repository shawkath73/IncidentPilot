"""Runbooks, postmortems and policies the agent retrieves from.

These are short, original documents written for this project. The last group are
deliberate distractors so retrieval has to discriminate between topics.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Doc:
    id: str
    title: str
    body: str


DOCS: list[Doc] = [
    Doc("runbook-s3-public-access", "Runbook: S3 bucket readable by the public internet",
        "Symptom: objects in a bucket can be downloaded by anyone without signing in. Cause: Block Public "
        "Access is missing or partly disabled, or a bucket policy or ACL grants access to everyone. "
        "Fix: enable all four Block Public Access settings on the bucket, then confirm the bucket is "
        "no longer anonymous-readable. Check the bucket against the exceptions policy first."),
    Doc("postmortem-s3-customer-data-leak", "Postmortem: customer uploads exposed through a public bucket",
        "A bucket holding customer uploads had no Block Public Access configuration. A crawler found "
        "listings and downloaded invoices for six days before an external researcher reported it. "
        "Root cause: public access was never blocked at the bucket level. Actions: block public access "
        "on every bucket by default and scan weekly for drift."),
    Doc("policy-public-assets-exception", "Policy: approved public bucket exception",
        "The bucket acme-public-assets hosts the public marketing website and is intentionally readable "
        "by everyone. Do not enable Block Public Access on it. Any request to change its public access "
        "must be escalated to the security team for review. Encryption and versioning rules still apply."),
    Doc("runbook-s3-default-encryption", "Runbook: S3 bucket without default encryption",
        "Symptom: data at rest in a bucket is stored unencrypted, or a compliance scan reports missing "
        "server-side encryption. Fix: enable default AES256 (SSE-S3) encryption on the bucket. New "
        "objects are then encrypted automatically; existing objects keep their old state until rewritten."),
    Doc("postmortem-unencrypted-backup-audit-finding", "Postmortem: audit finding for unencrypted backups",
        "An external audit reported that backup objects were stored without encryption at rest. No data "
        "was exposed, but the finding delayed a certification by a quarter. Root cause: encryption was "
        "applied per object instead of as a bucket default. Action: set default encryption on every bucket."),
    Doc("runbook-s3-versioning", "Runbook: S3 versioning disabled",
        "Symptom: deleted or overwritten objects cannot be recovered. Cause: object versioning is off. "
        "Fix: enable versioning on the bucket so earlier versions are kept. Add a lifecycle rule later "
        "to expire old versions and control storage cost."),
    Doc("postmortem-accidental-delete-no-versions", "Postmortem: deleted files could not be restored",
        "An engineer ran a cleanup script against a logs bucket and removed a month of files. Versioning "
        "was off, so nothing could be restored and the team rebuilt data from other sources. Root cause: "
        "no version history. Action: enable versioning on every bucket that holds irreplaceable data."),
    Doc("runbook-sg-open-ssh", "Runbook: SSH reachable from the whole internet",
        "Symptom: a security group allows TCP port 22 from 0.0.0.0/0, so any address can attempt to log in "
        "to the servers. Fix: remove the 0.0.0.0/0 rule for port 22. Engineers should connect through the "
        "VPN range 10.0.0.0/16 or Session Manager instead."),
    Doc("postmortem-ssh-brute-force", "Postmortem: brute-force logins against exposed servers",
        "Authentication logs showed thousands of failed logins per hour from unknown addresses against a "
        "web server. Port 22 was open to the world. No account was compromised, but the noise hid a real "
        "alert. Root cause: an open SSH rule. Action: restrict remote login ports to known ranges."),
    Doc("policy-remote-access", "Policy: who may connect to servers remotely",
        "Remote administration ports (SSH 22, RDP 3389) must never be open to 0.0.0.0/0. Staff connect "
        "through the corporate VPN range 10.0.0.0/16 or through Session Manager. Exposed rules are "
        "removed immediately and reported in the weekly review."),
    Doc("runbook-sg-open-rdp", "Runbook: Windows Remote Desktop exposed to the internet",
        "Symptom: a security group allows TCP port 3389 from 0.0.0.0/0, exposing Windows Remote Desktop. "
        "Fix: remove the 0.0.0.0/0 rule for port 3389 and require VPN access instead."),
    Doc("postmortem-rdp-ransomware", "Postmortem: ransomware through an exposed remote desktop port",
        "Attackers guessed a weak password on a Windows host whose port 3389 was open to the world and "
        "encrypted its disks. Recovery took four days. Root cause: public remote desktop access. Action: "
        "close 3389 to the internet and add multi-factor authentication."),
    # ---- distractors ----------------------------------------------------
    Doc("runbook-rds-failover", "Runbook: database failover took longer than expected",
        "Multi-AZ failover normally completes in one to two minutes. Long failovers usually come from "
        "large uncommitted transactions or DNS caching in clients. Check recovery logs and client retries."),
    Doc("runbook-iam-access-key-rotation", "Runbook: rotating old IAM access keys",
        "Keys older than ninety days must be rotated. Create the new key, update the application, confirm "
        "traffic uses it, then deactivate and delete the old key."),
    Doc("runbook-lambda-timeouts", "Runbook: Lambda function times out",
        "Check duration metrics, cold starts and downstream latency. Raise the timeout only after "
        "confirming the dependency is healthy. Consider provisioned concurrency for latency-sensitive "
        "paths."),
    Doc("runbook-cloudwatch-alarm-noise", "Runbook: noisy CloudWatch alarms",
        "Reduce flapping by increasing the evaluation period, using datapoints-to-alarm, and alarming on "
        "percentiles instead of averages."),
    Doc("runbook-dynamodb-throttling", "Runbook: DynamoDB throttled requests",
        "Hot partition keys or low provisioned capacity cause throttling. Spread keys, enable on-demand "
        "capacity or autoscaling, and add jittered retries."),
    Doc("runbook-ebs-snapshot-lifecycle", "Runbook: EBS snapshot retention",
        "Use a lifecycle policy to take daily snapshots and keep thirty. Tag snapshots by application so "
        "cost reports can attribute storage."),
    Doc("runbook-elb-5xx-spike", "Runbook: load balancer 5xx spike",
        "Compare target 5xx with load balancer 5xx. Target errors point to the application; balancer "
        "errors point to capacity or no healthy targets. Check recent deployments first."),
    Doc("runbook-route53-failover", "Runbook: DNS failover did not trigger",
        "Failover routing needs a health check attached to the primary record and a low TTL. Verify the "
        "health check path returns success from the checkers' regions."),
    Doc("runbook-cloudfront-invalidation", "Runbook: stale content after a deploy",
        "Create an invalidation for changed paths or use versioned filenames. Avoid invalidating everything "
        "on every deploy because it adds cost and cache misses."),
    Doc("runbook-kms-key-policy-lockout", "Runbook: KMS key policy lockout",
        "If no principal can use a key, the key policy removed the account root. Use an administrator to "
        "restore a policy that grants the account root access."),
    Doc("runbook-vpc-peering-routes", "Runbook: peered VPCs cannot talk to each other",
        "Both VPC route tables need a route to the peer CIDR, and security groups must allow the traffic. "
        "Overlapping CIDR ranges cannot be peered."),
    Doc("runbook-ecs-task-oom", "Runbook: container killed for running out of memory",
        "Compare the task memory limit with real usage. Raise the limit or fix leaks; set a soft limit "
        "so one container cannot starve others."),
    Doc("runbook-sqs-dlq-growth", "Runbook: dead-letter queue keeps growing",
        "Inspect failed messages for a shared cause, fix the consumer, then redrive messages from the "
        "dead-letter queue back to the source queue."),
]

DOC_IDS = {d.id for d in DOCS}
