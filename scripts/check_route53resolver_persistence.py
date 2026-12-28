"""Exercise DNS Firewall against the VPC created by check_ec2_persistence."""

import json
import sys
from uuid import uuid4

import boto3

phase = sys.argv[1]
endpoint = "http://localhost:4566"
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
regions = [r for r in session.get_available_regions("ec2") if r.startswith("eu-")]
region = regions[0]
resolver, ec2, ssm = [
    session.client(service, region_name=region, endpoint_url=endpoint)
    for service in ("route53resolver", "ec2", "ssm")
]
parameter = "/checks/resolver"
vpc = json.loads(ssm.get_parameter(Name="/checks/network")["Parameter"]["Value"])["Network"]
name = "recovery-firewall"


def present(client, group_id, list_id):
    groups = client.list_firewall_rule_groups()["FirewallRuleGroups"]
    lists = client.list_firewall_domain_lists()["FirewallDomainLists"]
    return group_id in {g["Id"] for g in groups}, list_id in {d["Id"] for d in lists}


if phase == "upgrade":
    domain_list = resolver.create_firewall_domain_list(Name=name, CreatorRequestId=str(uuid4()))[
        "FirewallDomainList"
    ]
    list_id = domain_list["Id"]
    for domain in ("example.test", "old.test"):
        resolver.update_firewall_domains(
            FirewallDomainListId=list_id, Operation="ADD", Domains=[domain]
        )
    group = resolver.create_firewall_rule_group(
        Name=name, CreatorRequestId=str(uuid4()), Tags=[{"Key": "stage", "Value": "initial"}]
    )["FirewallRuleGroup"]
    resolver.create_firewall_rule(
        Name=name,
        CreatorRequestId=str(uuid4()),
        FirewallRuleGroupId=group["Id"],
        FirewallDomainListId=list_id,
        Action="ALLOW",
        Priority=10,
    )
    link = resolver.associate_firewall_rule_group(
        Name=name,
        CreatorRequestId=str(uuid4()),
        FirewallRuleGroupId=group["Id"],
        VpcId=vpc,
        Priority=200,
    )["FirewallRuleGroupAssociation"]
    ssm.put_parameter(
        Name=parameter, Type="String", Value=json.dumps([group["Id"], list_id, link["Id"]])
    )

group_id, list_id, link_id = json.loads(ssm.get_parameter(Name=parameter)["Parameter"]["Value"])
tenant = boto3.Session(aws_access_key_id=str(uuid4().int)[:12], aws_secret_access_key="test")
for owner, location in ((tenant, region), (session, regions[1])):
    other = owner.client("route53resolver", region_name=location, endpoint_url=endpoint)
    assert present(other, group_id, list_id) == (False, False)

if phase == "deleted":
    assert present(resolver, group_id, list_id) == (False, False)
    try:
        resolver.get_firewall_rule_group_association(FirewallRuleGroupAssociationId=link_id)
    except resolver.exceptions.ResourceNotFoundException:
        pass
    else:
        raise AssertionError("Deleted VPC association was restored")
else:
    updated = phase == "restart"
    group = resolver.get_firewall_rule_group(FirewallRuleGroupId=group_id)["FirewallRuleGroup"]
    assert group["RuleCount"] == 1
    assert resolver.list_tags_for_resource(ResourceArn=group["Arn"])["Tags"] == [
        {"Key": "stage", "Value": "updated" if updated else "initial"}
    ]
    domains = resolver.list_firewall_domains(FirewallDomainListId=list_id)["Domains"]
    assert sorted(domains) == (["example.test"] if updated else ["example.test", "old.test"])
    assert resolver.get_firewall_domain_list(FirewallDomainListId=list_id)["FirewallDomainList"][
        "DomainCount"
    ] == len(domains)
    (rule,) = resolver.list_firewall_rules(FirewallRuleGroupId=group_id)["FirewallRules"]
    assert rule["FirewallDomainListId"] == list_id and rule["Priority"] == (20 if updated else 10)
    link = resolver.get_firewall_rule_group_association(FirewallRuleGroupAssociationId=link_id)[
        "FirewallRuleGroupAssociation"
    ]
    assert link["FirewallRuleGroupId"] == group_id and link["Priority"] == (300 if updated else 200)
    assert link["VpcId"] == vpc == ec2.describe_vpcs(VpcIds=[vpc])["Vpcs"][0]["VpcId"]
    if phase == "recover":
        resolver.update_firewall_domains(
            FirewallDomainListId=list_id, Operation="REMOVE", Domains=["old.test"]
        )
        resolver.update_firewall_rule(
            FirewallRuleGroupId=group_id, FirewallDomainListId=list_id, Priority=20
        )
        resolver.update_firewall_rule_group_association(
            FirewallRuleGroupAssociationId=link_id, Priority=300
        )
        resolver.tag_resource(ResourceArn=group["Arn"], Tags=[{"Key": "stage", "Value": "updated"}])
    if phase == "restart":
        resolver.disassociate_firewall_rule_group(FirewallRuleGroupAssociationId=link_id)
        resolver.delete_firewall_rule(FirewallRuleGroupId=group_id, FirewallDomainListId=list_id)
        resolver.delete_firewall_rule_group(FirewallRuleGroupId=group_id)
        resolver.delete_firewall_domain_list(FirewallDomainListId=list_id)
print("PASS Route 53 Resolver DNS Firewall and VPC association", phase)
