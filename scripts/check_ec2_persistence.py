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


def routing() -> None:
    vpc, subnet = ids["Network"], ids["Private"]
    path = parameter + "/routing"
    destination = "0.0.0.0/0"
    rule = {"Protocol": "6", "CidrBlock": destination, "PortRange": {"From": 443, "To": 443}}
    if phase == "routing":
        (main,) = ec2.describe_route_tables(Filters=filters)["RouteTables"]
        (default,) = ec2.describe_network_acls(Filters=filters)["NetworkAcls"]
        gateway = ec2.create_internet_gateway()["InternetGateway"]["InternetGatewayId"]
        ec2.attach_internet_gateway(InternetGatewayId=gateway, VpcId=vpc)
        allocation = ec2.allocate_address(Domain="vpc")["AllocationId"]
        nat = ec2.create_nat_gateway(
            SubnetId=subnet, AllocationId=allocation, ConnectivityType="public"
        )["NatGateway"]
        table = ec2.create_route_table(VpcId=vpc)["RouteTable"]["RouteTableId"]
        link = ec2.associate_route_table(RouteTableId=table, SubnetId=subnet)["AssociationId"]
        ec2.create_route(
            RouteTableId=table, DestinationCidrBlock=destination, NatGatewayId=nat["NatGatewayId"]
        )
        acl = ec2.create_network_acl(VpcId=vpc)["NetworkAcl"]["NetworkAclId"]
        association = ec2.replace_network_acl_association(
            AssociationId=default["Associations"][0]["NetworkAclAssociationId"], NetworkAclId=acl
        )["NewAssociationId"]
        for egress, number in [(False, 90), (False, 100), (True, 90)]:
            ec2.create_network_acl_entry(
                NetworkAclId=acl, Egress=egress, RuleNumber=number, RuleAction="allow", **rule
            )
        ec2.create_tags(
            Resources=[table, acl, gateway, nat["NatGatewayId"]],
            Tags=[{"Key": "role", "Value": "edge"}],
        )
        saved = {
            "main": main["RouteTableId"],
            "main_link": main["Associations"][0]["RouteTableAssociationId"],
            "default": default["NetworkAclId"],
            "gateway": gateway,
            "nat": nat["NatGatewayId"],
            "address": nat["NatGatewayAddresses"][0],
            "table": table,
            "link": link,
            "acl": acl,
            "association": association,
        }
        ssm.put_parameter(Name=path, Type="String", Value=json.dumps(saved))
    saved = json.loads(ssm.get_parameter(Name=path)["Parameter"]["Value"])
    table, acl, gateway, nat = (saved[k] for k in ("table", "acl", "gateway", "nat"))
    tables = {
        t["RouteTableId"]: t for t in ec2.describe_route_tables(Filters=filters)["RouteTables"]
    }
    acls = {a["NetworkAclId"]: a for a in ec2.describe_network_acls(Filters=filters)["NetworkAcls"]}
    if phase == "deleted":
        assert not tables and not acls
        assert nat not in {n["NatGatewayId"] for n in ec2.describe_nat_gateways()["NatGateways"]}
        assert gateway not in {
            g["InternetGatewayId"] for g in ec2.describe_internet_gateways()["InternetGateways"]
        }
        assert saved["address"]["AllocationId"] not in {
            a["AllocationId"] for a in ec2.describe_addresses()["Addresses"]
        }
        return
    assert set(tables) == {table, saved["main"]} and set(acls) == {acl, saved["default"]}
    assert tables[saved["main"]]["Associations"][0]["RouteTableAssociationId"] == saved["main_link"]
    assert tables[table]["Associations"][0]["RouteTableAssociationId"] == saved["link"]
    assert acls[acl]["Associations"][0]["NetworkAclAssociationId"] == saved["association"]
    (igw,) = ec2.describe_internet_gateways(InternetGatewayIds=[gateway])["InternetGateways"]
    assert igw["Attachments"][0]["VpcId"] == vpc
    (restored,) = ec2.describe_nat_gateways(NatGatewayIds=[nat])["NatGateways"]
    assert restored["NatGatewayAddresses"] == [saved["address"]]
    for resource in (igw, restored, tables[table], acls[acl]):
        assert {"Key": "role", "Value": "edge"} in resource["Tags"]
    (eni,) = ec2.describe_network_interfaces(
        NetworkInterfaceIds=[saved["address"]["NetworkInterfaceId"]]
    )["NetworkInterfaces"]
    assert eni["SubnetId"] == subnet and eni["PrivateIpAddress"] == saved["address"]["PrivateIp"]
    (route,) = [r for r in tables[table]["Routes"] if r.get("DestinationCidrBlock") == destination]
    updated = phase == "restart"
    assert route["GatewayId" if updated else "NatGatewayId"] == (gateway if updated else nat)
    entries = {(e["Egress"], e["RuleNumber"]): e["RuleAction"] for e in acls[acl]["Entries"]}
    assert entries[(False, 90)] == ("deny" if updated else "allow")
    assert entries[(True, 90)] == entries[(False, 100)] == "allow"
    if phase == "recover":
        ec2.replace_route(RouteTableId=table, DestinationCidrBlock=destination, GatewayId=gateway)
        ec2.replace_network_acl_entry(
            NetworkAclId=acl, Egress=False, RuleNumber=90, RuleAction="deny", **rule
        )
    if updated:
        ec2.replace_network_acl_association(
            AssociationId=saved["association"], NetworkAclId=saved["default"]
        )
        ec2.delete_network_acl(NetworkAclId=acl)
        ec2.disassociate_route_table(AssociationId=saved["link"])
        ec2.delete_route_table(RouteTableId=table)
        ec2.delete_nat_gateway(NatGatewayId=nat)
        ec2.release_address(AllocationId=saved["address"]["AllocationId"])
        ec2.detach_internet_gateway(InternetGatewayId=gateway, VpcId=vpc)
        ec2.delete_internet_gateway(InternetGatewayId=gateway)


if phase in ("routing", "recover", "restart", "deleted"):
    routing()
    print("PASS EC2 routing, gateways and ACLs", phase)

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
