"""Check Route 53 and SES in the disposable offline persistence container."""

import json
import sys

import boto3
from dnslib import DNSRecord

phase = sys.argv[1]
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
region = next(r for r in session.get_available_regions("s3") if r.startswith("eu-"))
dns, ses = [
    session.client(name, region_name=region, endpoint_url="http://localhost:4566")
    for name in ("route53", "ses")
]
domain = "persist.example.test"
address = "sender@" + domain
host = "api." + domain + "."
name = "persistence-test"


def check_dns(value: str) -> None:
    reply = DNSRecord.parse(DNSRecord.question(host, "A").send("127.0.0.1", 53, timeout=5))
    assert [str(rr.rdata) for rr in reply.rr] == [value], reply


def change(zone: str, action: str, value: str) -> None:
    record = {"Name": host, "Type": "A", "TTL": 60, "ResourceRecords": [{"Value": value}]}
    dns.change_resource_record_sets(
        HostedZoneId=zone,
        ChangeBatch={"Changes": [{"Action": action, "ResourceRecordSet": record}]},
    )


def template(subject: str) -> dict:
    return {
        "TemplateName": name,
        "SubjectPart": subject + " {{user}}",
        "TextPart": "Hello {{user}}",
    }


if phase == "upgrade":
    zone_id = dns.create_hosted_zone(Name=domain, CallerReference=name)["HostedZone"]["Id"]
    change(zone_id, "CREATE", "192.0.2.10")
    ses.verify_domain_identity(Domain=domain)
    ses.verify_email_identity(EmailAddress=address)
    ses.create_template(Template=template("Welcome"))
    ses.create_configuration_set(ConfigurationSet={"Name": name})

if phase == "deleted":
    assert not dns.list_hosted_zones()["HostedZones"]
    assert not ses.list_identities()["Identities"]
    assert not ses.list_configuration_sets().get("ConfigurationSets")
    assert not ses.list_templates().get("TemplatesMetadata")
    print("PASS Route 53 and SES deletion")
    sys.exit()

# Resolve before issuing a Route 53 request to exercise startup restoration.
value = "192.0.2.11" if phase == "restart" else "192.0.2.10"
check_dns(value)
zones = dns.list_hosted_zones()["HostedZones"]
assert len(zones) == 1 and zones[0]["Name"] == domain + "."
zone_id = zones[0]["Id"]
records = dns.list_resource_record_sets(HostedZoneId=zone_id)["ResourceRecordSets"]
assert [r["ResourceRecords"] for r in records if r["Name"] == host] == [[{"Value": value}]]
assert {address, domain} <= set(ses.list_identities()["Identities"])
assert {"Name": name} in ses.list_configuration_sets()["ConfigurationSets"]
rendered = ses.test_render_template(TemplateName=name, TemplateData=json.dumps({"user": "Ada"}))
subject = "Updated" if phase == "restart" else "Welcome"
assert f"Subject: {subject} Ada" in rendered["RenderedTemplate"]
if phase == "recover":
    change(zone_id, "UPSERT", "192.0.2.11")
    check_dns("192.0.2.11")
    ses.update_template(Template=template("Updated"))
elif phase == "restart":
    change(zone_id, "DELETE", value)
    dns.delete_hosted_zone(Id=zone_id)
    for identity in (address, domain):
        ses.delete_identity(Identity=identity)
    ses.delete_template(TemplateName=name)
    ses.delete_configuration_set(ConfigurationSetName=name)
print("PASS DNS answers and SES rendering", phase)
