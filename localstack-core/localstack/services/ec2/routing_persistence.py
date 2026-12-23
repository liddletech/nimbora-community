"""Persist EC2 routing and the dependencies owned by NAT gateways."""

from datetime import datetime

from moto.ec2.models import EC2Backend
from moto.ec2.models.elastic_ip_addresses import ElasticAddress
from moto.ec2.models.elastic_network_interfaces import NetworkInterface
from moto.ec2.models.internet_gateways import InternetGateway
from moto.ec2.models.nat_gateways import NatGateway
from moto.ec2.models.network_acls import NetworkAcl, NetworkAclAssociation, NetworkAclEntry
from moto.ec2.models.route_tables import Route, RouteTable

from localstack.state.snapshot_io import SnapshotCorrupt

MUTATIONS = {
    "CreateRouteTable",
    "DeleteRouteTable",
    "AssociateRouteTable",
    "DisassociateRouteTable",
    "ReplaceRouteTableAssociation",
    "CreateRoute",
    "ReplaceRoute",
    "DeleteRoute",
    "CreateInternetGateway",
    "AttachInternetGateway",
    "DetachInternetGateway",
    "DeleteInternetGateway",
    "AllocateAddress",
    "ReleaseAddress",
    "AssociateAddress",
    "DisassociateAddress",
    "CreateNatGateway",
    "DeleteNatGateway",
    "CreateNetworkAcl",
    "DeleteNetworkAcl",
    "CreateNetworkAclEntry",
    "DeleteNetworkAclEntry",
    "ReplaceNetworkAclEntry",
    "ReplaceNetworkAclAssociation",
}
ENTRY_FIELDS = (
    "rule_number",
    "protocol",
    "rule_action",
    "egress",
    "cidr_block",
    "ipv6_cidr_block",
    "icmp_code",
    "icmp_type",
    "port_range_from",
    "port_range_to",
)


def dump_routing(backend: EC2Backend, subnets: dict) -> dict:
    gateways = {
        g.id: g.vpc.id if g.vpc and g.vpc.id in backend.vpcs else None
        for g in backend.internet_gateways.values()
    }
    nats = {
        n.id: {
            "subnet": n.subnet_id,
            "type": n.connectivity_type or "public",
            "allocation": n.address_set[0].get("allocationId"),
            "created": n._created_at.isoformat(),
            "eni": n._eni.id,
            "mac": n._eni.mac_address,
            "private": n.private_ip,
        }
        for n in backend.nat_gateways.values()
        if n.state != "deleted" and n.subnet_id in subnets
    }
    interfaces = {n["eni"] for n in nats.values()}
    addresses = {}
    nat_interfaces = {n._eni.id for n in backend.nat_gateways.values()}
    for address in backend.addresses:
        if not address.allocation_id or address.instance:
            continue
        if address.eni and address.eni.id not in nat_interfaces:
            continue
        # Moto keeps the ENI attached after deleting a NAT gateway.
        attached = address.eni and address.eni.id in interfaces
        addresses[address.allocation_id] = {
            "public": address.public_ip,
            "eni": address.eni.id if attached else None,
            "association": address.association_id if attached else None,
        }
    tables = {}
    for table in backend.route_tables.values():
        if table.vpc_id not in backend.vpcs:
            continue
        routes = []
        for route in table.routes.values():
            if route.destination_prefix_list:
                continue
            gateway = route.gateway.id if route.gateway else None
            nat = route.nat_gateway.id if route.nat_gateway else None
            if route.local or gateway in gateways or nat in nats:
                routes.append(
                    {
                        "ipv4": route.destination_cidr_block,
                        "ipv6": route.destination_ipv6_cidr_block,
                        "local": route.local,
                        "gateway": gateway,
                        "nat": nat,
                    }
                )
        tables[table.id] = {
            "vpc": table.vpc_id,
            "main": table.main_association_id,
            "associations": {
                key: value
                for key, value in table.associations.items()
                if value in subnets or value in gateways
            },
            "routes": routes,
        }
    acls = {
        acl.id: {
            "vpc": acl.vpc_id,
            "default": acl.default,
            "associations": {
                k: a.subnet_id for k, a in acl.associations.items() if a.subnet_id in subnets
            },
            "entries": [
                {key: getattr(entry, key) for key in ENTRY_FIELDS}
                for entry in acl.network_acl_entries
            ],
        }
        for acl in backend.network_acls.values()
        if acl.vpc_id in backend.vpcs
    }
    return {
        "internet_gateways": gateways,
        "nat_gateways": nats,
        "addresses": addresses,
        "route_tables": tables,
        "network_acls": acls,
    }


def _restore_gateways(backend: EC2Backend, data: dict, subnets: dict) -> None:
    for uid, vpc in data["internet_gateways"].items():
        if vpc is not None and vpc not in backend.vpcs:
            raise SnapshotCorrupt("Unknown internet gateway VPC")
        gateway = InternetGateway(backend)
        gateway.id = uid
        gateway.vpc = backend.vpcs.get(vpc)
        backend.internet_gateways[uid] = gateway

    for uid, fields in data["nat_gateways"].items():
        subnet = fields["subnet"]
        if (
            subnet not in subnets
            or fields["eni"] in backend.enis
            or fields["type"] not in ("public", "private")
        ):
            raise SnapshotCorrupt("Invalid NAT gateway dependency")
        eni = NetworkInterface(backend, backend.get_subnet(subnet), fields["private"])
        eni.id = fields["eni"]
        eni.mac_address = fields["mac"]
        backend.enis[eni.id] = eni
        # The constructor would allocate a fresh interface and associate an address.
        nat = NatGateway.__new__(NatGateway)
        nat.id = uid
        nat.ec2_backend = backend
        nat._eni = eni
        nat.subnet_id = subnet
        nat.vpc_id = subnets[subnet]["vpc"]
        nat.connectivity_type = fields["type"]
        nat.state = "available"
        nat.private_ip = fields["private"]
        nat._created_at = datetime.fromisoformat(fields["created"])
        nat.address_set = [{"networkInterfaceId": eni.id, "privateIp": nat.private_ip}]
        backend.nat_gateways[uid] = nat

    by_eni = {n._eni.id: n for n in backend.nat_gateways.values()}
    for uid, fields in data["addresses"].items():
        address = ElasticAddress(backend, "vpc", fields["public"])
        address.id = address.allocation_id = uid
        if fields["eni"]:
            nat = by_eni.get(fields["eni"])
            if (
                not nat
                or nat.connectivity_type != "public"
                or nat._eni.public_ip
                or not fields["association"]
            ):
                raise SnapshotCorrupt("Invalid NAT address association")
            address.eni = nat._eni
            address.eni.public_ip = address.public_ip
            address.association_id = fields["association"]
            nat.address_set[0].update(
                allocationId=uid, publicIp=address.public_ip, associationId=address.association_id
            )
        backend.addresses.append(address)
    if any(
        n.address_set[0].get("allocationId") != data["nat_gateways"][n.id]["allocation"]
        for n in by_eni.values()
    ):
        raise SnapshotCorrupt("Missing public NAT address")


def load_routing(backend: EC2Backend, snapshot: dict) -> None:
    data = snapshot["routing"]
    subnets = snapshot["subnets"]
    _restore_gateways(backend, data, subnets)
    mains = set()
    targets = set()
    for uid, fields in data["route_tables"].items():
        vpc = fields["vpc"]
        if vpc not in backend.vpcs or (fields["main"] and vpc in mains):
            raise SnapshotCorrupt("Invalid main route table")
        table = RouteTable(backend, uid, vpc)
        table.main_association_id = fields["main"]
        if table.main_association_id:
            mains.add(vpc)
        for key, target in fields["associations"].items():
            if target in targets or (
                subnets.get(target, {}).get("vpc") != vpc
                and data["internet_gateways"].get(target) != vpc
            ):
                raise SnapshotCorrupt("Invalid route table association")
            targets.add(target)
            table.associations[key] = target
        for record in fields["routes"]:
            gateway = backend.internet_gateways.get(record["gateway"])
            nat = backend.nat_gateways.get(record["nat"])
            if (
                sum(map(bool, (record["local"], record["gateway"], record["nat"]))) != 1
                or bool(record["ipv4"]) == bool(record["ipv6"])
                or (record["gateway"] and (not gateway or (gateway.vpc and gateway.vpc.id != vpc)))
                or (record["nat"] and (not nat or nat.vpc_id != vpc))
            ):
                raise SnapshotCorrupt("Invalid route target")
            route = Route(
                table,
                record["ipv4"],
                record["ipv6"],
                local=record["local"],
                gateway=gateway,
                nat_gateway=nat,
            )
            if route.id in table.routes:
                raise SnapshotCorrupt("Duplicate route")
            table.routes[route.id] = route
        backend.route_tables[uid] = table
    if mains != backend.vpcs.keys():
        raise SnapshotCorrupt("Missing main route table")

    associated = set()
    defaults = set()
    for uid, fields in data["network_acls"].items():
        vpc = fields["vpc"]
        if vpc not in backend.vpcs or fields["default"] != (uid == snapshot["vpcs"][vpc]["acl"]):
            raise SnapshotCorrupt("Invalid network ACL parent")
        acl = NetworkAcl(backend, uid, vpc, fields["default"])
        if acl.default:
            defaults.add(vpc)
        for key, subnet in fields["associations"].items():
            if subnet in associated or subnets.get(subnet, {}).get("vpc") != vpc:
                raise SnapshotCorrupt("Invalid network ACL association")
            associated.add(subnet)
            acl.associations[key] = NetworkAclAssociation(backend, key, subnet, uid)
        rules = set()
        for entry in fields["entries"]:
            identity = (entry["egress"], entry["rule_number"])
            if identity in rules or entry["rule_action"] not in ("allow", "deny"):
                raise SnapshotCorrupt("Invalid network ACL entry")
            rules.add(identity)
            acl.network_acl_entries.append(NetworkAclEntry(backend, uid, **entry))
        backend.network_acls[uid] = acl
    if defaults != backend.vpcs.keys() or associated != subnets.keys():
        raise SnapshotCorrupt("Incomplete network ACL mappings")
