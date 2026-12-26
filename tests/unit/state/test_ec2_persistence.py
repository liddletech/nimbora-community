import json

import pytest
from moto.ec2.models import EC2Backend

from localstack.state.snapshot_io import SnapshotCorrupt


@pytest.fixture
def network(state_account_id, state_region_name):
    backend = EC2Backend(state_region_name, state_account_id)
    vpc = backend.create_vpc("10.24.0.0/16", amazon_provided_ipv6_cidr_block=True)
    vpc.enable_dns_hostnames = True
    zone = backend.describe_availability_zones()[0].name
    subnet = backend.create_subnet(vpc.id, "10.24.1.0/24", availability_zone=zone)
    subnet.map_public_ip_on_launch = True
    client = backend.create_security_group("client", "client", vpc_id=vpc.id)
    server = backend.create_security_group("server", "server", vpc_id=vpc.id)
    backend.authorize_security_group_ingress(
        server.id, "tcp", "443", "443", [], source_groups=[{"GroupId": client.id}]
    )
    backend.authorize_security_group_ingress(
        client.id, "tcp", "80", "80", [{"CidrIp": "10.24.0.0/16", "Description": "local"}]
    )
    client.egress_rules.clear()
    backend.create_tags([vpc.id, subnet.id, client.id, server.ingress_rules[0].id], {"env": "dev"})
    return backend, vpc, subnet, client, server


def test_network_roundtrip(network):
    from localstack.services.ec2.persistence import dump_backend, load_backend

    backend, vpc, subnet, client, server = network
    saved = json.loads(json.dumps(dump_backend(backend)))
    restored = EC2Backend(backend.region_name, backend.account_id)
    load_backend(restored, saved)
    assert dump_backend(restored) == saved
    assert restored.default_vpc.id == backend.default_vpc.id
    assert restored.get_vpc(vpc.id).enable_dns_hostnames
    assert restored.get_subnet(subnet.id).map_public_ip_on_launch
    assert not restored.get_security_group_from_id(client.id).egress_rules
    rule = restored.get_security_group_from_id(server.id).ingress_rules[0]
    assert rule.source_group["GroupId"] == client.id
    assert restored.tags[rule.id] == {"env": "dev"}
    assert len(restored.route_tables) == len(restored.network_acls) == len(backend.vpcs)
    assert restored.get_security_group_from_id(client.id).ingress_rules[0].description == "local"


def test_missing_network_parent_rejected(network, tmp_path):
    from localstack.services.ec2.persistence import dump_backend
    from localstack.state.backup import backup, verify
    from localstack.state.snapshot_io import JsonSnapshot

    backend, vpc, *_ = network
    data = dump_backend(backend)
    del data["vpcs"][vpc.id]
    root = tmp_path / "state"
    JsonSnapshot(root / "ec2/state.json").save({backend.account_id: {backend.region_name: data}})
    backup(root, tmp_path / "copy")
    with pytest.raises(SnapshotCorrupt):
        verify(tmp_path / "copy", strict=True)


def test_deleted_network_does_not_reappear(network):
    from localstack.services.ec2.persistence import dump_backend, load_backend

    backend, vpc, subnet, client, server = network
    backend.delete_subnet(subnet.id)
    backend.delete_security_group(group_id=server.id)
    backend.delete_security_group(group_id=client.id)
    backend.delete_vpc(vpc.id)
    restored = EC2Backend(backend.region_name, backend.account_id)
    load_backend(restored, dump_backend(backend))
    assert set(restored.vpcs) == {backend.default_vpc.id}
    assert not restored.get_security_group_from_id(client.id)
    assert subnet.id not in restored.tags


def test_ec2_disabled(monkeypatch):
    from localstack import config
    from localstack.services import providers
    from localstack.services.ec2 import persistence

    monkeypatch.setattr(config, "PERSISTENCE", False)
    monkeypatch.setattr(
        persistence, "enable_persistence", lambda *_: pytest.fail("unexpected snapshot")
    )
    service = providers.ec2.factory().create_service()
    assert persistence.MUTATIONS <= service.skeleton.dispatch_table.keys()


def test_source_group_deleted_before_snapshot(network):
    from localstack.services.ec2.persistence import dump_backend, load_backend

    backend, _, _, client, server = network
    backend.delete_security_group(group_id=client.id)
    data = dump_backend(backend)
    restored = EC2Backend(backend.region_name, backend.account_id)
    load_backend(restored, data)
    assert not restored.get_security_group_from_id(client.id)
    assert (
        restored.get_security_group_from_id(server.id).ingress_rules[0].source_group["GroupId"]
        == client.id
    )


def test_missing_source_group_after_snapshot(network):
    from localstack.services.ec2.persistence import dump_backend, load_backend

    backend, _, _, client, _ = network
    data = dump_backend(backend)
    del data["groups"][client.id]
    with pytest.raises(SnapshotCorrupt, match="security group"):
        load_backend(backend, data)
    assert backend.get_security_group_from_id(client.id) is client


def test_no_generated_default_after_deletion(network):
    from localstack.services.ec2.persistence import dump_backend, load_backend

    backend, vpc, *_ = network
    default = backend.default_vpc
    for subnet in backend.describe_subnets(filters={"vpc-id": [default.id]}):
        backend.delete_subnet(subnet.id)
    backend.delete_vpc(default.id)
    restored = EC2Backend(backend.region_name, backend.account_id)
    load_backend(restored, dump_backend(backend))
    assert restored.default_vpc is None
    assert list(restored.vpcs) == [vpc.id]


@pytest.fixture
def routed(network):
    backend, vpc, subnet, *_ = network
    igw = backend.create_internet_gateway()
    backend.attach_internet_gateway(igw.id, vpc.id)
    address = backend.allocate_address("vpc")
    nat = backend.create_nat_gateway(subnet.id, address.allocation_id)
    table = backend.create_route_table(vpc.id)
    backend.associate_route_table(table.id, subnet_id=subnet.id)
    backend.create_route(table.id, "0.0.0.0/0", nat_gateway_id=nat.id)
    backend.create_route(table.id, None, "::/0", gateway_id=igw.id)
    acl = backend.create_network_acl(vpc.id)
    default = next(a for a in backend.network_acls.values() if a.vpc_id == vpc.id and a.default)
    backend.replace_network_acl_association(next(iter(default.associations)), acl.id)
    for number, outbound in [(90, True), (100, False), (90, False)]:
        backend.create_network_acl_entry(
            acl.id, number, "6", "allow", outbound, "0.0.0.0/0", None, None, 443, 443, None
        )
    backend.create_tags([nat.id, table.id, igw.id, acl.id], {"stage": "dev"})
    return backend, nat, table, acl


def test_routed_network(routed):
    from localstack.services.ec2.persistence import dump_backend, load_backend

    backend, nat, table, acl = routed
    data = json.loads(json.dumps(dump_backend(backend)))
    restored = EC2Backend(backend.region_name, backend.account_id)
    load_backend(restored, data)
    assert restored.nat_gateways[nat.id]._eni is restored.enis[nat._eni.id]
    assert restored.addresses[0].eni is restored.enis[nat._eni.id]
    assert restored.route_tables[table.id].associations == table.associations
    assert restored.network_acls[acl.id].associations.keys() == acl.associations.keys()
    assert dump_backend(restored) == data


@pytest.mark.parametrize(
    "missing", ["nat_gateways", "addresses", "internet_gateways", "network_acls", "route_tables"]
)
def test_missing_routing_dependency(routed, missing):
    from localstack.services.ec2.persistence import dump_backend, load_backend

    backend, *_ = routed
    data = dump_backend(backend)
    data["routing"][missing].clear()
    with pytest.raises(SnapshotCorrupt):
        load_backend(EC2Backend(backend.region_name, backend.account_id), data)


def test_alpha4_network_upgrade(network):
    from localstack.services.ec2.persistence import dump_backend, load_backend

    backend, vpc, subnet, *_ = network
    data = dump_backend(backend)
    data.pop("routing", None)
    restored = EC2Backend(backend.region_name, backend.account_id)
    load_backend(restored, data)
    acl = restored.network_acls[data["vpcs"][vpc.id]["acl"]]
    assert next(iter(acl.associations.values())).subnet_id == subnet.id
    assert len(restored.route_tables) == len(backend.vpcs)


@pytest.fixture
def private_network(network):
    backend, vpc, subnet, *_ = network
    nat = backend.create_nat_gateway(subnet.id, None, connectivity_type="private")
    address = backend.allocate_address("vpc")
    table = backend.create_route_table(vpc.id)
    main = next(
        t for t in backend.route_tables.values() if t.vpc_id == vpc.id and t.main_association_id
    )
    new_main = backend.replace_route_table_association(main.main_association_id, table.id)
    return backend, nat, address, table, new_main


def test_private_nat_and_main_replacement(private_network):
    from localstack.services.ec2.persistence import dump_backend, load_backend

    backend, nat, address, table, new_main = private_network
    restored = EC2Backend(backend.region_name, backend.account_id)
    load_backend(restored, json.loads(json.dumps(dump_backend(backend))))
    assert restored.route_tables[table.id].main_association_id == new_main
    assert restored.nat_gateways[nat.id].address_set == nat.address_set
    assert restored.addresses[0].allocation_id == address.allocation_id
    assert restored.addresses[0].eni is None


def test_deleted_nat_releases_interface(routed):
    from localstack.services.ec2.persistence import dump_backend, load_backend

    backend, nat, table, _ = routed
    backend.delete_nat_gateway(nat.id)
    restored = EC2Backend(backend.region_name, backend.account_id)
    load_backend(restored, dump_backend(backend))
    assert not restored.nat_gateways and not restored.enis
    assert all(not r.nat_gateway for r in restored.route_tables[table.id].routes.values())
    assert restored.addresses[0].eni is None


def test_duplicate_acl_rule_rejected(routed, tmp_path):
    from localstack.services.ec2.persistence import dump_backend
    from localstack.state.backup import backup, verify
    from localstack.state.snapshot_io import JsonSnapshot

    backend, _, _, acl = routed
    data = dump_backend(backend)
    entries = data["routing"]["network_acls"][acl.id]["entries"]
    entries.append(entries[0])
    root = tmp_path / "state"
    JsonSnapshot(root / "ec2/state.json").save({backend.account_id: {backend.region_name: data}})
    backup(root, tmp_path / "copy")
    with pytest.raises(SnapshotCorrupt):
        verify(tmp_path / "copy", strict=True)
