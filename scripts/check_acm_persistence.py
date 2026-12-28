"""Verify ACM certificate identity, key export, import, tags and isolation offline."""

import hashlib
import json
import sys
from uuid import uuid4

import boto3
from cryptography import x509
from cryptography.hazmat.primitives import serialization

phase = sys.argv[1]
endpoint = "http://localhost:4566"
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
regions = [r for r in session.get_available_regions("acm") if r.startswith("eu-")]
region = regions[0]
client = session.client("acm", region_name=region, endpoint_url=endpoint)
ssm = session.client("ssm", region_name=region, endpoint_url=endpoint)
parameter = "/checks/acm"
domain = "recovery.example.test"
tags = [{"Key": "stage", "Value": "initial"}]


def export(arn: str) -> tuple[bytes, bytes]:
    password = uuid4().hex.encode()
    result = client.export_certificate(CertificateArn=arn, Passphrase=password)
    cert = result["Certificate"].encode()
    key = serialization.load_pem_private_key(result["PrivateKey"].encode(), password)
    assert key.public_key() == x509.load_pem_x509_certificate(cert).public_key()
    return cert, key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )


if phase == "memory":
    from pathlib import Path

    arn = client.request_certificate(DomainName=domain)["CertificateArn"]
    assert client.describe_certificate(CertificateArn=arn)["Certificate"]["DomainName"] == domain
    assert not list(Path("/var/lib/localstack/state/acm").glob("state.json*"))
    print("PASS ACM memory-only without a snapshot key")
    sys.exit(0)

if phase == "upgrade":
    assert not client.list_certificates()["CertificateSummaryList"]
    arn = client.request_certificate(
        DomainName=domain,
        SubjectAlternativeNames=["other.example.test"],
        Tags=tags,
        Options={"Export": "ENABLED"},
    )["CertificateArn"]
    cert, key = export(arn)
    imported = client.import_certificate(Certificate=cert, PrivateKey=key, Tags=tags)[
        "CertificateArn"
    ]
    ssm.put_parameter(
        Name=parameter,
        Type="String",
        Value=json.dumps([arn, imported, hashlib.sha256(cert).hexdigest()]),
    )

arn, imported, digest = json.loads(ssm.get_parameter(Name=parameter)["Parameter"]["Value"])
tenant = boto3.Session(aws_access_key_id=str(uuid4().int)[:12], aws_secret_access_key="test")
for owner, location in ((tenant, region), (session, regions[1])):
    other = owner.client("acm", region_name=location, endpoint_url=endpoint)
    assert not other.list_certificates()["CertificateSummaryList"]

if phase != "deleted":
    cert, key = export(arn)
    assert hashlib.sha256(cert).hexdigest() == digest
for identifier, kind in [(arn, "AMAZON_ISSUED"), (imported, "IMPORTED")]:
    if phase == "deleted":
        try:
            client.describe_certificate(CertificateArn=identifier)
        except client.exceptions.ResourceNotFoundException:
            continue
        raise AssertionError("Deleted ACM certificate returned after restart")
    detail = client.describe_certificate(CertificateArn=identifier)["Certificate"]
    assert detail["Type"] == kind and detail["DomainName"] == domain
    assert "other.example.test" in detail["SubjectAlternativeNames"]
    assert client.get_certificate(CertificateArn=identifier)["Certificate"].encode() == cert
    expected = [{"Key": "restored", "Value": "yes"}] if phase == "restart" else tags
    assert client.list_tags_for_certificate(CertificateArn=identifier)["Tags"] == expected
    if phase == "recover":
        client.remove_tags_from_certificate(CertificateArn=identifier, Tags=tags)
        client.add_tags_to_certificate(
            CertificateArn=identifier, Tags=[{"Key": "restored", "Value": "yes"}]
        )
    if phase == "restart":
        client.delete_certificate(CertificateArn=identifier)
print("PASS ACM certificates, key export, tags and isolation", phase)
