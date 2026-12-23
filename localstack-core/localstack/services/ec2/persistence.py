"""Persist EC2 network definitions without instances."""

from moto.ec2 import ec2_backends
from moto.ec2.models import EC2Backend
from moto.ec2.models.network_acls import NetworkAcl
from moto.ec2.models.security_groups import SecurityGroup, SecurityGroupRule
from moto.ec2.models.subnets import Subnet
from moto.ec2.models.vpcs import VPC

from localstack.services.ec2 import routing_persistence
from localstack.services.plugins import Service
from localstack.state.persistence import persist_moto_backends
from localstack.state.snapshot_io import SnapshotCorrupt

MUTATIONS = routing_persistence.MUTATIONS | {
    "CreateVpc",
    "CreateDefaultVpc",
    "ModifyVpcAttribute",
    "ModifyVpcTenancy",
    "DeleteVpc",
    "AssociateVpcCidrBlock",
    "DisassociateVpcCidrBlock",
    "CreateSubnet",
    "CreateDefaultSubnet",
    "ModifySubnetAttribute",
    "DeleteSubnet",
    "AssociateSubnetCidrBlock",
    "DisassociateSubnetCidrBlock",
    "CreateSecurityGroup",
    "DeleteSecurityGroup",
    "ModifySecurityGroupRules",
    "AuthorizeSecurityGroupIngress",
    "AuthorizeSecurityGroupEgress",
    "RevokeSecurityGroupIngress",
    "RevokeSecurityGroupEgress",
    "UpdateSecurityGroupRuleDescriptionsIngress",
    "UpdateSecurityGroupRuleDescriptionsEgress",
    "CreateTags",
    "DeleteTags",
}
VPC_ATTRIBUTES = (
    "enable_dns_support",
    "enable_dns_hostnames",
    "enable_network_address_usage_metrics",
)
SUBNET_ATTRIBUTES = (
    "assign_ipv6_address_on_creation",
    "private_dns_name_options_on_launch",
    "enable_dns64",
)


def dump_backend(backend: EC2Backend) -> dict:
    acls = {acl.vpc_id: acl.id for acl in backend.network_acls.values() if acl.default}
    vpcs = {
        v.id: {
            "cidr": v.cidr_block,
            "default": v.is_default,
            "tenancy": v.instance_tenancy,
            "associations": v._cidr_block_association_set,
            "acl": acls.get(v.id),
            "attributes": {key: getattr(v, key) for key in VPC_ATTRIBUTES},
        }
        for v in backend.vpcs.values()
    }
    subnets = {
        s.id: {
            "vpc": s.vpc_id,
            "cidr": s.cidr_block,
            "zone": s.availability_zone,
            "default": s.default_for_az,
            "public": s.map_public_ip_on_launch,
            "ipv6_native": s.ipv6_native,
            "ipv6": s.ipv6_cidr_block_associations,
            "attributes": {key: getattr(s, key) for key in SUBNET_ATTRIBUTES if hasattr(s, key)},
        }
        for s in backend.describe_subnets()
    }
    groups = {}
    ids = set(vpcs) | set(subnets)
    for vpc_id in vpcs:
        for group in backend.groups.get(vpc_id, {}).values():
            rules = {}
            for rule in [*group.ingress_rules, *group.egress_rules]:
                rules[rule.id] = {
                    "ip_protocol": rule.ip_protocol,
                    "from_port": rule.from_port,
                    "to_port": rule.to_port,
                    "ip_range": rule.ip_range,
                    "source_group": rule.source_group,
                    "prefix_list_id": {"PrefixListId": rule.prefix_list_id}
                    if rule.prefix_list_id
                    else None,
                    "is_egress": rule.is_egress,
                }
            groups[group.id] = {
                "vpc": vpc_id,
                "name": group.name,
                "description": group.description,
                "default": group.is_default,
                "rules": rules,
            }
            ids.add(group.id)
            ids.update(rules)
    # Moto can retain rules after their source group has been deleted.
    references = {
        source
        for group in groups.values()
        for rule in group["rules"].values()
        if (source := rule["source_group"].get("GroupId"))
    }
    routing = routing_persistence.dump_routing(backend, subnets)
    for resources in routing.values():
        ids.update(resources)
    ids.update(n["eni"] for n in routing["nat_gateways"].values())
    # Keep an empty network explicit so a deleted default VPC stays deleted.
    return {
        "vpcs": vpcs,
        "routing": routing,
        "subnets": subnets,
        "groups": groups,
        "external_groups": sorted(references - groups.keys()),
        "tags": {key: value for key, value in backend.tags.items() if key in ids and value},
    }


def load_backend(backend: EC2Backend, data: dict) -> None:
    vpcs, subnets, groups = data["vpcs"], data["subnets"], data["groups"]
    if sum(v["default"] for v in vpcs.values()) > 1:
        raise SnapshotCorrupt("Duplicate default VPC")
    if any(item["vpc"] not in vpcs for item in (*subnets.values(), *groups.values())):
        raise SnapshotCorrupt("Missing EC2 parent VPC")
    external = set(data["external_groups"])
    for group in groups.values():
        for rule in group["rules"].values():
            source = rule["source_group"].get("GroupId")
            if source and source not in groups and source not in external:
                raise SnapshotCorrupt("Missing referenced security group")

    # Moto creates a new default network when a backend is first accessed.
    backend.vpcs.clear()
    backend.route_tables.clear()
    backend.network_acls.clear()
    backend.subnets.clear()
    backend.groups.clear()
    backend.internet_gateways.clear()
    backend.nat_gateways.clear()
    backend.enis.clear()
    backend.addresses.clear()
    for uid, fields in vpcs.items():
        vpc = VPC(backend, uid, fields["cidr"], fields["default"], fields["tenancy"])
        vpc._cidr_block_association_set = fields["associations"]
        for key in VPC_ATTRIBUTES:
            setattr(vpc, key, fields["attributes"][key])
        backend.vpcs[uid] = vpc
        if "routing" in data:
            continue
        backend.create_route_table(uid, main=True)
        # CloudFormation stores the default ACL ID alongside the VPC.
        if acl_id := fields["acl"]:
            backend.network_acls[acl_id] = NetworkAcl(backend, acl_id, uid, default=True)
            backend.add_default_entries(acl_id)
        else:
            backend.create_network_acl(uid, default=True)
    backend.default_vpc = backend.get_default_vpc()

    # Moto may assign a zone outside the requested region when no AZ was supplied.
    zones = {zone.name: zone for region in backend.zones.values() for zone in region}
    for uid, fields in subnets.items():
        zone = zones.get(fields["zone"])
        if zone is None:
            raise SnapshotCorrupt("Unknown subnet availability zone")
        ipv6 = next(iter(fields["ipv6"].values()), {}).get("ipv6CidrBlock")
        subnet = Subnet(
            backend,
            uid,
            fields["vpc"],
            fields["cidr"],
            ipv6,
            zone,
            fields["default"],
            fields["public"],
            fields["ipv6_native"],
        )
        subnet.ipv6_cidr_block_associations = fields["ipv6"]
        for key in SUBNET_ATTRIBUTES:
            if key in fields["attributes"]:
                setattr(subnet, key, fields["attributes"][key])
        backend.subnets[zone.name][uid] = subnet
        if "routing" not in data:
            backend.associate_default_network_acl_with_subnet(uid, subnet.vpc_id)

    for uid, fields in groups.items():
        group = SecurityGroup(
            backend,
            uid,
            fields["name"],
            fields["description"],
            vpc_id=fields["vpc"],
            is_default=fields["default"],
        )
        # Replace constructor-generated allow-all rules, including when all were revoked.
        group.egress_rules.clear()
        for rule_id, attrs in fields["rules"].items():
            rule = SecurityGroupRule(backend, group_id=uid, **attrs)
            rule.id = rule_id
            rules = group.egress_rules if rule.is_egress else group.ingress_rules
            rules.append(rule)
        backend.groups[group.vpc_id][uid] = group
    if "routing" in data:
        routing_persistence.load_routing(backend, data)
    backend.tags.update(data["tags"])


def enable_persistence(service: Service) -> None:
    persist_moto_backends(
        service.skeleton.dispatch_table, MUTATIONS, "ec2", ec2_backends, dump_backend, load_backend
    )
