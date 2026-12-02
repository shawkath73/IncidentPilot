"""A simulated AWS account (moto) seeded with realistic misconfigurations.

Everything runs in-process: boto3 calls are intercepted by moto, and fake
credentials are set, so this code can never reach a real AWS account.
"""

from __future__ import annotations

import os
import threading

import boto3
import moto

REGION = "us-east-1"
OPEN = [{"CidrIp": "0.0.0.0/0"}]
PRIVATE = [{"CidrIp": "10.0.0.0/16"}]


class Sandbox:
    def __init__(self) -> None:
        self._mock = None
        self.lock = threading.RLock()
        self.sg_ids: dict[str, str] = {}

    @property
    def active(self) -> bool:
        return self._mock is not None

    def start(self) -> None:
        # Fake credentials: never let a real credential chain be consulted.
        os.environ["AWS_ACCESS_KEY_ID"] = "sandbox"
        os.environ["AWS_SECRET_ACCESS_KEY"] = "sandbox"
        os.environ["AWS_DEFAULT_REGION"] = REGION
        os.environ.pop("AWS_PROFILE", None)
        os.environ.pop("AWS_SESSION_TOKEN", None)
        self._mock = moto.mock_aws()
        self._mock.start(reset=True)
        self.seed()

    def stop(self) -> None:
        if self._mock is not None:
            self._mock.stop()
            self._mock = None

    def reset(self) -> None:
        with self.lock:
            self.stop()
            self.start()

    def client(self, service: str):
        if not self.active:
            raise RuntimeError("Sandbox is not running; refusing to create AWS clients.")
        return boto3.client(service, region_name=REGION)

    # ---- seed data -------------------------------------------------------
    def seed(self) -> None:
        s3, ec2 = self.client("s3"), self.client("ec2")
        pab_all = {
            "BlockPublicAcls": True,
            "IgnorePublicAcls": True,
            "BlockPublicPolicy": True,
            "RestrictPublicBuckets": True,
        }
        sse = {"Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]}

        # name: (public access block, encryption, versioning)
        buckets = {
            "acme-customer-uploads": (False, False, False),  # three problems
            "acme-app-logs": (True, True, False),  # versioning only
            "acme-public-assets": (False, False, True),  # intentionally public site
            "acme-backups": (True, True, True),  # fully compliant
        }
        for name, (pab, enc, ver) in buckets.items():
            s3.create_bucket(Bucket=name)
            if pab:
                s3.put_public_access_block(Bucket=name, PublicAccessBlockConfiguration=pab_all)
            if enc:
                s3.put_bucket_encryption(Bucket=name, ServerSideEncryptionConfiguration=sse)
            if ver:
                s3.put_bucket_versioning(Bucket=name, VersioningConfiguration={"Status": "Enabled"})

        def group(name: str, rules: list[tuple[int, list[dict]]]) -> None:
            gid = ec2.create_security_group(GroupName=name, Description=f"{name} (sandbox)")["GroupId"]
            self.sg_ids[name] = gid
            for port, cidrs in rules:
                ec2.authorize_security_group_ingress(
                    GroupId=gid,
                    IpPermissions=[
                        {"IpProtocol": "tcp", "FromPort": port, "ToPort": port, "IpRanges": cidrs}
                    ],
                )

        group("web-sg", [(443, OPEN), (22, OPEN)])  # SSH open to the world
        group("bastion-sg", [(22, OPEN), (3389, OPEN)])  # SSH and RDP open
        group("db-sg", [(3306, PRIVATE)])  # compliant
