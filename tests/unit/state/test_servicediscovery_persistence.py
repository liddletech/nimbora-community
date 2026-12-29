import json

import pytest

from localstack.aws.api import CommonServiceException
from localstack.state.snapshot_io import SnapshotCorrupt


@pytest.fixture
def registry(state_account_id, state_region_name):
    from localstack.services.servicediscovery.provider import Registry

    registry = Registry(state_account_id, state_region_name)
    op = registry.create_http_namespace(Name="test", Tags=[{"Key": "stage", "Value": "dev"}])
    ns = registry.get_operation(**op)["Operation"]["Targets"]["NAMESPACE"]
    service = registry.create_service(
        Name="api", NamespaceId=ns, HealthCheckCustomConfig={"FailureThreshold": 1}
    )["Service"]
    args = {"ServiceId": service["Id"], "InstanceId": "worker"}
    registry.register_instance(**args, Attributes={"stage": "qa"})
    registry.update_instance_custom_health_status(**args, Status="UNHEALTHY")
    return registry, args


def test_cloud_map_round_trip(registry):
    from localstack.services.servicediscovery.persistence import validate_store
    from localstack.services.servicediscovery.provider import Registry

    original, args = registry
    data = json.loads(json.dumps(original.data))
    validate_store(data, original.account, original.region)
    restored = Registry(original.account, original.region, data)
    query = {"NamespaceName": "test", "ServiceName": "api"}
    assert not restored.discover_instances(**query, HealthStatus="HEALTHY")["Instances"]
    result = restored.discover_instances(**query, HealthStatus="ALL")
    assert result["Instances"][0]["HealthStatus"] == "UNHEALTHY"
    restored.register_instance(**args, Attributes={"stage": "prod"})
    assert restored.list_instances(ServiceId=args["ServiceId"])["Instances"] == [
        {"Id": "worker", "Attributes": {"stage": "prod"}}
    ]
    with pytest.raises(CommonServiceException, match="instances"):
        restored.delete_service(Id=args["ServiceId"])
    restored.deregister_instance(**args)
    assert not restored.discover_instances(**query)["Instances"]
    assert (
        restored.discover_instances_revision(**query)["InstancesRevision"]
        > result["InstancesRevision"]
    )


@pytest.mark.parametrize("field", ["namespace", "health", "revision", "tags"])
def test_cloud_map_invalid_snapshot(registry, field):
    from localstack.services.servicediscovery.persistence import validate_store

    original, args = registry
    data = json.loads(json.dumps(original.data))
    service = data["services"][args["ServiceId"]]
    if field == "namespace":
        data["namespaces"].clear()
    elif field == "health":
        service["instances"]["worker"]["health"] = "bad"
    else:
        service[field] = False
    with pytest.raises(SnapshotCorrupt):
        validate_store(data, original.account, original.region)


def test_cloud_map_discovery_and_isolation(registry):
    original, args = registry
    query = {"NamespaceName": "test", "ServiceName": "api"}
    result = original.discover_instances(
        **query, HealthStatus="HEALTHY_OR_ELSE_ALL", OptionalParameters={"stage": "prod"}
    )
    assert result["Instances"][0]["InstanceId"] == "worker"
    assert not original.discover_instances(
        **query, HealthStatus="ALL", QueryParameters={"stage": "prod"}
    )["Instances"]
    ns = original.get_service(Id=args["ServiceId"])["Service"]["NamespaceId"]
    with pytest.raises(CommonServiceException, match="contains services"):
        original.delete_namespace(Id=ns)
    arn = original.get_namespace(Id=ns)["Namespace"]["Arn"]
    original.tag_resource(ResourceARN=arn, Tags=[{"Key": "owner", "Value": "qa"}])
    original.untag_resource(ResourceARN=arn, TagKeys=["stage"])
    assert original.list_tags_for_resource(ResourceARN=arn)["Tags"] == [
        {"Key": "owner", "Value": "qa"}
    ]


def test_encrypted_cloud_map_backup(registry, tmp_path, monkeypatch):
    import os

    from localstack.state.backup import backup, restore
    from localstack.state.snapshot_io import JsonSnapshot

    original, args = registry
    key = tmp_path / "key"
    key.write_bytes(os.urandom(32))
    monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(key))
    snapshot = JsonSnapshot(tmp_path / "source/servicediscovery/state.json")
    data = {original.account: {original.region: original.data}}
    snapshot.save(data)
    for path in (snapshot.path, snapshot.mirror):
        assert args["ServiceId"].encode() not in path.read_bytes()
    backup(tmp_path / "source", tmp_path / "copy", strict=True)
    restore(tmp_path / "copy", tmp_path / "restored", strict=True)
    assert JsonSnapshot(tmp_path / "restored/servicediscovery/state.json").load() == data


@pytest.fixture
def namespaces(state_account_id, state_region_name):
    from localstack.services.servicediscovery.provider import Registry

    registry = Registry(state_account_id, state_region_name)
    resources = []
    for name in ("billing", "orders"):
        operation = registry.create_http_namespace(Name=name, CreatorRequestId=name)
        ns = registry.get_operation(**operation)["Operation"]["Targets"]["NAMESPACE"]
        service = registry.create_service(Name="api", NamespaceId=ns, CreatorRequestId=name)[
            "Service"
        ]
        registry.register_instance(
            ServiceId=service["Id"],
            InstanceId="worker",
            Attributes={"source": name},
            CreatorRequestId=name,
        )
        resources.append((name, ns, service["Id"], operation))
    return registry, resources


def test_namespace_filters_and_pagination(namespaces):
    registry, resources = namespaces
    first = registry.list_namespaces(MaxResults=1)
    second = registry.list_namespaces(NextToken=first["NextToken"], MaxResults=1)
    assert first["Namespaces"] + second["Namespaces"] == registry.list_namespaces()["Namespaces"]
    assert "NextToken" not in second
    for name, ns, sid, operation in resources:
        services = registry.list_services(Filters=[{"Name": "NAMESPACE_ID", "Values": [ns]}])
        assert [s["Id"] for s in services["Services"]] == [sid]
        result = registry.discover_instances(
            NamespaceName=name, ServiceName="api", HealthStatus="UNHEALTHY"
        )
        assert result["Instances"][0]["Attributes"] == {"source": name}
        assert registry.create_http_namespace(Name=name, CreatorRequestId=name) == operation
        assert (
            registry.create_service(Name="api", NamespaceId=ns, CreatorRequestId=name)["Service"][
                "Id"
            ]
            == sid
        )
        assert registry.get_service(Id=sid)["Service"]["InstanceCount"] == 1


def test_registration_retry_preserves_revision(namespaces):
    registry, resources = namespaces
    name, _, sid, _ = resources[0]
    query = {"NamespaceName": name, "ServiceName": "api"}
    before = registry.discover_instances_revision(**query)
    registry.register_instance(
        ServiceId=sid, InstanceId="worker", Attributes={"source": name}, CreatorRequestId=name
    )
    assert registry.discover_instances_revision(**query) == before
    with pytest.raises(CommonServiceException) as exc:
        registry.update_instance_custom_health_status(
            ServiceId=sid, InstanceId="worker", Status="UNHEALTHY"
        )
    assert exc.value.code == "CustomHealthNotFound"
