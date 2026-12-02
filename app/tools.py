"""Allowlisted remediation tools. The agent can only pick from this list, and only
for the resource named in the finding it is working on."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .sandbox import Sandbox
from .scanner import CHECKS, RDP, SSH, Finding


class ToolError(Exception):
    """A requested action was not allowed or could not be performed."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    fixes: tuple[str, ...]
    run: Callable[[Sandbox, Finding], str]


def _block_public(sb: Sandbox, f: Finding) -> str:
    sb.client("s3").put_public_access_block(Bucket=f.resource, PublicAccessBlockConfiguration={
        "BlockPublicAcls": True, "IgnorePublicAcls": True,
        "BlockPublicPolicy": True, "RestrictPublicBuckets": True})
    return f"Enabled all four Block Public Access settings on {f.label}."


def _encrypt(sb: Sandbox, f: Finding) -> str:
    sb.client("s3").put_bucket_encryption(Bucket=f.resource, ServerSideEncryptionConfiguration={
        "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]})
    return f"Enabled default AES256 encryption on {f.label}."


def _version(sb: Sandbox, f: Finding) -> str:
    sb.client("s3").put_bucket_versioning(
        Bucket=f.resource, VersioningConfiguration={"Status": "Enabled"})
    return f"Enabled versioning on {f.label}."


def _revoke(sb: Sandbox, f: Finding) -> str:
    port = SSH if f.check == "sg_open_ssh" else RDP
    ec2 = sb.client("ec2")
    group = ec2.describe_security_groups(GroupIds=[f.resource])["SecurityGroups"][0]
    revoked = 0
    for perm in group["IpPermissions"]:
        if not any(r.get("CidrIp") == "0.0.0.0/0" for r in perm.get("IpRanges", [])):
            continue
        covers = perm["IpProtocol"] == "-1" or (
            perm["IpProtocol"] == "tcp" and perm.get("FromPort", 0) <= port <= perm.get("ToPort", 65535))
        if not covers:
            continue
        rule = {"IpProtocol": perm["IpProtocol"], "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}
        if perm["IpProtocol"] != "-1":
            rule.update(FromPort=perm["FromPort"], ToPort=perm["ToPort"])
        ec2.revoke_security_group_ingress(GroupId=f.resource, IpPermissions=[rule])
        revoked += 1
    return f"Revoked {revoked} rule(s) allowing TCP {port} from 0.0.0.0/0 on {f.label}."


def _escalate(sb: Sandbox, f: Finding) -> str:
    return f"Escalated {f.label} to the security team. No change was made."


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("block_s3_public_access", "Enable S3 Block Public Access on a bucket.",
         ("s3_public_access",), _block_public),
    Tool("enable_s3_encryption", "Turn on default AES256 encryption for a bucket.",
         ("s3_encryption",), _encrypt),
    Tool("enable_s3_versioning", "Turn on object versioning for a bucket.",
         ("s3_versioning",), _version),
    Tool("revoke_open_ingress", "Remove the 0.0.0.0/0 rule for SSH or RDP from a security group.",
         ("sg_open_ssh", "sg_open_rdp"), _revoke),
    Tool("escalate_to_human",
         "Make no change and hand the finding to a person (approved exceptions, or anything unclear).",
         tuple(CHECKS), _escalate),
]}


def catalog() -> list[dict]:
    return [{"name": t.name, "description": t.description} for t in TOOLS.values()]


def validate(finding: Finding, tool_name: str, args: dict) -> Tool:
    """Check that a proposed action is allowed for this finding. Raises ToolError otherwise."""
    tool = TOOLS.get(tool_name)
    if tool is None:
        raise ToolError(f"Unknown tool '{tool_name}'.")
    if finding.check not in tool.fixes:
        raise ToolError(f"Tool '{tool_name}' does not address '{finding.check}'.")
    if args.get("resource") != finding.resource:
        raise ToolError("Tool arguments must name exactly the resource in the finding.")
    return tool


def execute(sb: Sandbox, finding: Finding, tool_name: str, args: dict) -> tuple[str, bool]:
    """Run an allowlisted tool for a finding. Returns (summary, changed)."""
    tool = validate(finding, tool_name, args)
    return tool.run(sb, finding), tool_name != "escalate_to_human"
