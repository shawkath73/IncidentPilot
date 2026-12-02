"""Deterministic compliance checks. These, not the LLM, decide whether a fix worked."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass

from botocore.exceptions import ClientError

from .sandbox import Sandbox

SSH, RDP = 22, 3389


@dataclass(frozen=True)
class Finding:
    id: str
    check: str
    resource: str  # bucket name or security-group id
    label: str  # human name (bucket name or security-group name)
    severity: str
    title: str
    detail: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class CheckSpec:
    name: str
    severity: str
    title: str
    detail: str
    resources: Callable[[Sandbox], list[tuple[str, str]]]  # (resource, label)
    compliant: Callable[[Sandbox, str], bool]


def _buckets(sb: Sandbox) -> list[tuple[str, str]]:
    return [(b["Name"], b["Name"]) for b in sb.client("s3").list_buckets()["Buckets"]]


def _groups(sb: Sandbox) -> list[tuple[str, str]]:
    groups = sb.client("ec2").describe_security_groups()["SecurityGroups"]
    return [(g["GroupId"], g["GroupName"]) for g in groups if g["GroupName"] != "default"]


def public_access_blocked(sb: Sandbox, bucket: str) -> bool:
    try:
        cfg = sb.client("s3").get_public_access_block(Bucket=bucket)["PublicAccessBlockConfiguration"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "NoSuchPublicAccessBlockConfiguration":
            return False
        raise
    return all(cfg.get(k) for k in (
        "BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"))


def encrypted(sb: Sandbox, bucket: str) -> bool:
    try:
        sb.client("s3").get_bucket_encryption(Bucket=bucket)
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ServerSideEncryptionConfigurationNotFoundError":
            return False
        raise
    return True


def versioned(sb: Sandbox, bucket: str) -> bool:
    return sb.client("s3").get_bucket_versioning(Bucket=bucket).get("Status") == "Enabled"


def exposed_ports(sb: Sandbox, group_id: str) -> set[int]:
    """Ports reachable from 0.0.0.0/0 (only SSH and RDP are tracked)."""
    group = sb.client("ec2").describe_security_groups(GroupIds=[group_id])["SecurityGroups"][0]
    exposed: set[int] = set()
    for perm in group["IpPermissions"]:
        if not any(r.get("CidrIp") == "0.0.0.0/0" for r in perm.get("IpRanges", [])):
            continue
        if perm["IpProtocol"] == "-1":
            exposed |= {SSH, RDP}
        elif perm["IpProtocol"] == "tcp":
            lo, hi = perm.get("FromPort", 0), perm.get("ToPort", 65535)
            exposed |= {p for p in (SSH, RDP) if lo <= p <= hi}
    return exposed


CHECKS: dict[str, CheckSpec] = {
    spec.name: spec
    for spec in [
        CheckSpec("s3_public_access", "high", "S3 bucket does not block public access",
                  "Bucket {label} has no complete S3 Block Public Access configuration.",
                  _buckets, public_access_blocked),
        CheckSpec("s3_encryption", "medium", "S3 bucket has no default encryption",
                  "Bucket {label} has no default server-side encryption configured.",
                  _buckets, encrypted),
        CheckSpec("s3_versioning", "low", "S3 bucket versioning is disabled",
                  "Bucket {label} does not keep object versions, so deletes and overwrites are permanent.",
                  _buckets, versioned),
        CheckSpec("sg_open_ssh", "high", "Security group allows SSH from the internet",
                  "Security group {label} allows TCP 22 from 0.0.0.0/0.",
                  _groups, lambda sb, gid: SSH not in exposed_ports(sb, gid)),
        CheckSpec("sg_open_rdp", "high", "Security group allows RDP from the internet",
                  "Security group {label} allows TCP 3389 from 0.0.0.0/0.",
                  _groups, lambda sb, gid: RDP not in exposed_ports(sb, gid)),
    ]
}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def scan(sb: Sandbox) -> list[Finding]:
    findings: list[Finding] = []
    for spec in CHECKS.values():
        for resource, label in spec.resources(sb):
            if not spec.compliant(sb, resource):
                findings.append(Finding(
                    id=f"{spec.name}:{resource}", check=spec.name, resource=resource, label=label,
                    severity=spec.severity, title=spec.title, detail=spec.detail.format(label=label)))
    findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.label, f.check))
    return findings


def is_compliant(sb: Sandbox, finding: Finding) -> bool:
    """Re-run the single check that produced the finding."""
    return CHECKS[finding.check].compliant(sb, finding.resource)
