"""Exercise an isolated CloudFormation network through the local EC2 API."""

import json
import sys
from uuid import NAMESPACE_DNS, uuid5

import boto3

phase = sys.argv[1]
endpoint = "http://localhost:4566"
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
regions = [r for r in session.get_available_regions("ec2") if r.startswith("eu-")]
region = regions[0]
ec2, cfn, ssm = [
    session.client(service, region_name=region, endpoint_url=endpoint)
    for service in ("ec2", "cloudformation", "ssm")
]
stack = "network-check"
parameter = "/checks/network"
cidr = "10.42.0.0/16"


def wait(operation: str) -> None:
    cfn.get_waiter(f"stack_{operation}_complete").wait(
        StackName=stack, WaiterConfig={"Delay": 1, "MaxAttempts": 60}
    )


def defaults(client) -> list[str]:
    (vpc,) = [v for v in client.describe_vpcs()["Vpcs"] if v["IsDefault"]]
    filters = [{"Name": "vpc-id", "Values": [vpc["VpcId"]]}]
    return [
        vpc["VpcId"],
        *sorted(s["SubnetId"] for s in client.describe_subnets(Filters=filters)["Subnets"]),
    ]


if phase == "upgrade":
    zone = ec2.describe_availability_zones()["AvailabilityZones"][0]["ZoneName"]
    resources = {
        "Network": {
            "Type": "AWS::EC2::VPC",
            "Properties": {"CidrBlock": cidr},
        },
        "Private": {
            "Type": "AWS::EC2::Subnet",
            "Properties": {
                "VpcId": {"Ref": "Network"},
                "CidrBlock": "10.42.1.0/24",
                "AvailabilityZone": zone,
            },
        },
        "Client": {
            "Type": "AWS::EC2::SecurityGroup",
            "Properties": {"GroupDescription": "clients", "VpcId": {"Ref": "Network"}},
        },
        "Server": {
            "Type": "AWS::EC2::SecurityGroup",
            "Properties": {"GroupDescription": "servers", "VpcId": {"Ref": "Network"}},
        },
    }
    outputs = {name: {"Value": {"Ref": name}} for name in resources}
    cfn.create_stack(
        StackName=stack, TemplateBody=json.dumps({"Resources": resources, "Outputs": outputs})
    )
    wait("create")
    ids = {
        o["OutputKey"]: o["OutputValue"]
        for o in cfn.describe_stacks(StackName=stack)["Stacks"][0]["Outputs"]
    }
    ec2.modify_vpc_attribute(VpcId=ids["Network"], EnableDnsHostnames={"Value": True})
    ids["defaults"] = defaults(ec2)
    ids["zone"] = zone
    permission = {
        "IpProtocol": "tcp",
        "FromPort": 443,
        "ToPort": 443,
        "UserIdGroupPairs": [{"GroupId": ids["Client"]}],
    }
    ec2.authorize_security_group_ingress(GroupId=ids["Server"], IpPermissions=[permission])
    ec2.revoke_security_group_egress(
        GroupId=ids["Client"],
        IpPermissions=[{"IpProtocol": "-1", "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}],
    )
    (rule,) = [
        r
        for r in ec2.describe_security_group_rules(
            Filters=[{"Name": "group-id", "Values": [ids["Server"]]}]
        )["SecurityGroupRules"]
        if not r["IsEgress"]
    ]
    ids["rule"] = rule["SecurityGroupRuleId"]
    ec2.create_tags(
        Resources=[ids[k] for k in resources], Tags=[{"Key": "stage", "Value": "initial"}]
    )
    ssm.put_parameter(Name=parameter, Type="String", Value=json.dumps(ids))

ids = json.loads(ssm.get_parameter(Name=parameter)["Parameter"]["Value"])
assert defaults(ec2) == ids["defaults"]
filters = [{"Name": "vpc-id", "Values": [ids["Network"]]}]
if phase == "deleted":
    assert ids["Network"] not in {v["VpcId"] for v in ec2.describe_vpcs()["Vpcs"]}
    assert not ec2.describe_subnets(Filters=filters)["Subnets"]
    assert not ec2.describe_security_groups(Filters=filters)["SecurityGroups"]
else:
    (vpc,) = ec2.describe_vpcs(VpcIds=[ids["Network"]])["Vpcs"]
    assert vpc["CidrBlock"] == cidr
    assert ec2.describe_vpc_attribute(VpcId=vpc["VpcId"], Attribute="enableDnsHostnames")[
        "EnableDnsHostnames"
    ]["Value"]
    (subnet,) = ec2.describe_subnets(SubnetIds=[ids["Private"]])["Subnets"]
    assert subnet["VpcId"] == vpc["VpcId"] and subnet["AvailabilityZone"] == ids["zone"]
    groups = {
        g["GroupId"]: g for g in ec2.describe_security_groups(Filters=filters)["SecurityGroups"]
    }
    assert len(groups) == 3 and not groups[ids["Client"]]["IpPermissionsEgress"]
    for item in (vpc, subnet, groups[ids["Client"]], groups[ids["Server"]]):
        stage = "updated" if phase == "restart" and item is subnet else "initial"
        assert {"Key": "stage", "Value": stage} in item["Tags"]
    (rule,) = ec2.describe_security_group_rules(SecurityGroupRuleIds=[ids["rule"]])[
        "SecurityGroupRules"
    ]
    assert rule["GroupId"] == ids["Server"] and rule["FromPort"] == 443
    assert (
        groups[ids["Server"]]["IpPermissions"][0]["UserIdGroupPairs"][0]["GroupId"] == ids["Client"]
    )
    if phase == "recover":
        ec2.create_tags(Resources=[ids["Private"]], Tags=[{"Key": "stage", "Value": "updated"}])
    if phase == "restart":
        ec2.revoke_security_group_ingress(GroupId=ids["Server"], SecurityGroupRuleIds=[ids["rule"]])
        cfn.delete_stack(StackName=stack)
        wait("delete")

tenant = boto3.Session(
    aws_access_key_id=str(uuid5(NAMESPACE_DNS, "tenant.example.test").int)[:12],
    aws_secret_access_key="test",
)
for index, (owner, location) in enumerate([(session, regions[1]), (tenant, region)]):
    client = owner.client("ec2", region_name=location, endpoint_url=endpoint)
    if phase == "upgrade":
        client.create_vpc(
            CidrBlock=cidr,
            TagSpecifications=[
                {"ResourceType": "vpc", "Tags": [{"Key": "owner", "Value": str(index)}]}
            ],
        )
    matches = [v for v in client.describe_vpcs()["Vpcs"] if v["CidrBlock"] == cidr]
    if phase == "deleted":
        assert not matches
        continue
    (vpc,) = matches
    assert vpc["VpcId"] != ids["Network"] and {"Key": "owner", "Value": str(index)} in vpc["Tags"]
    if phase == "restart":
        client.delete_vpc(VpcId=vpc["VpcId"])
print("PASS EC2 network, rules, isolation and stack", phase)
