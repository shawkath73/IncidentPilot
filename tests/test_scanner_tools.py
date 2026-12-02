import pytest

from app import scanner, tools
from app.tools import ToolError


def by_id(sb):
    return {f.id.split(":")[0] + ":" + f.label: f for f in scanner.scan(sb)}


def test_seeded_faults_are_found_and_compliant_resources_are_not(sandbox):
    found = set(by_id(sandbox))
    assert found == {
        "s3_public_access:acme-customer-uploads", "s3_encryption:acme-customer-uploads",
        "s3_versioning:acme-customer-uploads", "s3_versioning:acme-app-logs",
        "s3_public_access:acme-public-assets", "s3_encryption:acme-public-assets",
        "sg_open_ssh:web-sg", "sg_open_ssh:bastion-sg", "sg_open_rdp:bastion-sg",
    }
    assert not any("acme-backups" in key or "db-sg" in key for key in found)


@pytest.mark.parametrize("key,tool", [
    ("s3_public_access:acme-customer-uploads", "block_s3_public_access"),
    ("s3_encryption:acme-customer-uploads", "enable_s3_encryption"),
    ("s3_versioning:acme-app-logs", "enable_s3_versioning"),
    ("sg_open_ssh:web-sg", "revoke_open_ingress"),
    ("sg_open_rdp:bastion-sg", "revoke_open_ingress"),
])
def test_each_tool_fixes_its_finding_and_the_rescan_confirms(sandbox, key, tool):
    finding = by_id(sandbox)[key]
    assert not scanner.is_compliant(sandbox, finding)
    summary, changed = tools.execute(sandbox, finding, tool, {"resource": finding.resource})
    assert changed and summary
    assert scanner.is_compliant(sandbox, finding)


def test_revoking_ssh_leaves_other_rules_alone(sandbox):
    finding = by_id(sandbox)["sg_open_ssh:web-sg"]
    tools.execute(sandbox, finding, "revoke_open_ingress", {"resource": finding.resource})
    group = sandbox.client("ec2").describe_security_groups(GroupIds=[finding.resource])["SecurityGroups"][0]
    assert [p["FromPort"] for p in group["IpPermissions"]] == [443]


def test_revoking_ssh_does_not_touch_rdp_on_the_same_group(sandbox):
    ssh = by_id(sandbox)["sg_open_ssh:bastion-sg"]
    tools.execute(sandbox, ssh, "revoke_open_ingress", {"resource": ssh.resource})
    rdp = by_id(sandbox)["sg_open_rdp:bastion-sg"]
    assert not scanner.is_compliant(sandbox, rdp)


def test_guardrails_reject_unknown_tool_wrong_tool_and_wrong_resource(sandbox):
    finding = by_id(sandbox)["s3_versioning:acme-app-logs"]
    with pytest.raises(ToolError, match="Unknown tool"):
        tools.execute(sandbox, finding, "delete_bucket", {"resource": finding.resource})
    with pytest.raises(ToolError, match="does not address"):
        tools.execute(sandbox, finding, "enable_s3_encryption", {"resource": finding.resource})
    with pytest.raises(ToolError, match="exactly the resource"):
        tools.execute(sandbox, finding, "enable_s3_versioning", {"resource": "acme-backups"})


def test_escalation_changes_nothing(sandbox):
    finding = by_id(sandbox)["s3_public_access:acme-public-assets"]
    _, changed = tools.execute(sandbox, finding, "escalate_to_human", {"resource": finding.resource})
    assert not changed
    assert not scanner.is_compliant(sandbox, finding)


def test_sandbox_refuses_clients_when_not_running():
    from app.sandbox import Sandbox
    with pytest.raises(RuntimeError):
        Sandbox().client("s3")
