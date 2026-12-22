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
