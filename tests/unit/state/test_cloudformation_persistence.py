import json

import pytest

from localstack.aws.api.cloudformation import StackStatus
from localstack.services.cloudformation.engine.validations import ValidationError
from localstack.services.cloudformation.stores import CloudFormationStore
from localstack.services.cloudformation.v2.entities import Stack
from localstack.services.cloudformation.v2.persistence import StackPersistence
from localstack.services.stores import AccountRegionBundle
from localstack.state.persistence import JsonSnapshot
from localstack.state.snapshot_io import snapshot_status


@pytest.fixture
def stack(state_account_id, state_region_name):
    stack = Stack(state_account_id, state_region_name, {"StackName": "demo"})
    stack.template = {"Resources": {}}
    stack.resolved_exports = {"demo": "value"}
    stack.set_stack_status(StackStatus.CREATE_COMPLETE)
    return stack


def restore(stack, tmp_path):
    snapshot = JsonSnapshot(tmp_path / "cloudformation" / "state.json")
    StackPersistence(snapshot).save(stack)
    stores = AccountRegionBundle("cloudformation", CloudFormationStore)
    reader = StackPersistence(snapshot)
    reader.load(stores)
    return reader, stores[stack.account_id][stack.region_name]


def test_stack_round_trip(stack, tmp_path):
    reader, store = restore(stack, tmp_path)
    loaded = store.stacks_v2[stack.stack_id]
    assert loaded.creation_time == stack.creation_time
    assert loaded.events == stack.events
    assert loaded.template == stack.template
    assert store.exports_v2["demo"]["Value"] == "value"
    loaded.set_stack_status(StackStatus.DELETE_COMPLETE)
    _, deleted = restore(loaded, tmp_path)
    assert not deleted.exports_v2
    assert not deleted.stacks_v2[stack.stack_id].is_active()


def test_interrupted_operation_does_not_resume(stack, tmp_path):
    stack.set_stack_status(StackStatus.UPDATE_IN_PROGRESS)
    reader, store = restore(stack, tmp_path)
    loaded = store.stacks_v2[stack.stack_id]
    assert loaded.status == StackStatus.UPDATE_FAILED
    with pytest.raises(ValidationError, match="interrupted"):
        reader.validate(loaded)


def test_no_echo_masks_resolved_value():
    from localstack.services.cloudformation.v2.provider import CloudformationProviderV2

    result = CloudformationProviderV2._render_resolved_parameters(
        {
            "Secret": {
                "given_value": "parameter-name",
                "resolved_value": "synthetic-secret",
                "no_echo": True,
            }
        }
    )
    assert result == [{"ParameterKey": "Secret", "ParameterValue": "****"}]


def test_missing_resource_does_not_replay(stack, tmp_path, monkeypatch):
    from unittest.mock import Mock

    from botocore.exceptions import ClientError

    from localstack.services.cloudformation.v2 import persistence

    stack.resolved_resources["Setting"] = {
        "Type": "AWS::SSM::Parameter",
        "Properties": {"Name": "/demo"},
    }
    reader, store = restore(stack, tmp_path)
    client = Mock()
    client.ssm.get_parameter.side_effect = ClientError(
        {"Error": {"Code": "ParameterNotFound", "Message": "sensitive-value"}}, "GetParameter"
    )
    monkeypatch.setattr(persistence, "connect_to", lambda **kwargs: client)
    with pytest.raises(ValidationError, match="Setting") as error:
        reader.validate(store.stacks_v2[stack.stack_id])
    assert "sensitive-value" not in str(error.value)
    client.ssm.put_parameter.assert_not_called()


def test_encrypted_stack_isolation(
    stack, tmp_path, monkeypatch, state_account_id, state_region_name
):
    import os

    from localstack.utils.strings import short_uid

    other_account = str(int(short_uid(), 16)).zfill(len(state_account_id))
    other = Stack(other_account, state_region_name, {"StackName": stack.stack_name})
    other.set_stack_status(StackStatus.CREATE_COMPLETE)
    key = tmp_path / "key"
    key.write_bytes(os.urandom(32))
    monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(key))
    snapshot = JsonSnapshot(tmp_path / "cloudformation" / "state.json")
    writer = StackPersistence(snapshot)
    stack.resolved_parameters = {"Secret": {"given_value": "synthetic-secret", "no_echo": True}}
    writer.save(stack)
    writer.save(other)
    assert b"synthetic-secret" not in snapshot.path.read_bytes()
    assert "synthetic-secret" not in json.dumps(snapshot_status(tmp_path))
    stores = AccountRegionBundle("cloudformation", CloudFormationStore)
    StackPersistence(snapshot).load(stores)
    assert list(stores[state_account_id][state_region_name].stacks_v2) == [stack.stack_id]
    assert list(stores[other_account][state_region_name].stacks_v2) == [other.stack_id]


def test_cloudformation_disabled(monkeypatch):
    from localstack import config
    from localstack.services.cloudformation.v2 import provider

    monkeypatch.setattr(config, "PERSISTENCE", False)
    monkeypatch.setattr(
        provider, "service_snapshot", lambda *args: pytest.fail("unexpected snapshot")
    )
    cfn = provider.CloudformationProviderV2()
    cfn.on_before_start()
    assert cfn.persistence is None


def test_missing_log_group_rejects_prefix_match(stack, tmp_path, monkeypatch):
    from unittest.mock import Mock

    from localstack.services.cloudformation.v2 import persistence

    stack.resolved_resources["Audit"] = {
        "Type": "AWS::Logs::LogGroup",
        "Properties": {"LogGroupName": "demo"},
    }
    reader, store = restore(stack, tmp_path)
    clients = Mock()
    clients.logs.describe_log_groups.return_value = {"logGroups": [{"logGroupName": "demo-other"}]}
    monkeypatch.setattr(persistence, "connect_to", lambda **kwargs: clients)
    with pytest.raises(ValidationError, match="Audit"):
        reader.validate(store.stacks_v2[stack.stack_id])


@pytest.mark.parametrize("kind", ["Key", "Alias"])
def test_restored_kms_reference_mismatch(stack, tmp_path, monkeypatch, kind):
    from unittest.mock import Mock

    from localstack.services.cloudformation.v2 import persistence

    props = (
        {"KeyId": "original", "Arn": "original-arn"}
        if kind == "Key"
        else {"AliasName": "alias/test", "TargetKeyId": "original"}
    )
    stack.resolved_resources["Encryption"] = {"Type": f"AWS::KMS::{kind}", "Properties": props}
    reader, store = restore(stack, tmp_path)
    clients = Mock()
    clients.kms.describe_key.return_value = {"KeyMetadata": {"Arn": "changed", "KeyId": "other"}}
    monkeypatch.setattr(persistence, "connect_to", lambda **kwargs: clients)
    with pytest.raises(ValidationError, match="Encryption"):
        reader.validate(store.stacks_v2[stack.stack_id])
    clients.kms.describe_key.return_value = {
        "KeyMetadata": {"Arn": "original-arn", "KeyId": "original"}
    }
    reader.validate(store.stacks_v2[stack.stack_id])


@pytest.mark.parametrize("kind", ["ScheduleGroup", "Schedule"])
def test_restored_scheduler_reference_mismatch(stack, tmp_path, monkeypatch, kind):
    from unittest.mock import Mock

    from localstack.services.cloudformation.v2 import persistence

    props = {"Name": "jobs", "Arn": "original"}
    if kind == "Schedule":
        props.update(GroupName="group", Target={"Arn": "queue"})
    stack.resolved_resources["Jobs"] = {"Type": f"AWS::Scheduler::{kind}", "Properties": props}
    reader, store = restore(stack, tmp_path)
    clients = Mock()
    clients.scheduler.get_schedule_group.return_value = {"Arn": "changed"}
    clients.scheduler.get_schedule.return_value = {"Arn": "original", "Target": {"Arn": "other"}}
    monkeypatch.setattr(persistence, "connect_to", lambda **kwargs: clients)
    with pytest.raises(ValidationError, match="Jobs"):
        reader.validate(store.stacks_v2[stack.stack_id])
    clients.scheduler.get_schedule_group.return_value = props
    clients.scheduler.get_schedule.return_value = props
    reader.validate(store.stacks_v2[stack.stack_id])
    if kind == "Schedule":
        clients.scheduler.get_schedule.assert_called_with(Name="jobs", GroupName="group")


def test_restored_alarm_reference(stack, tmp_path, monkeypatch):
    from unittest.mock import Mock

    from localstack.services.cloudformation.v2 import persistence

    stack.resolved_resources["Requests"] = {
        "Type": "AWS::CloudWatch::Alarm",
        "Properties": {"AlarmName": "requests", "Arn": "saved"},
    }
    reader, store = restore(stack, tmp_path)
    clients = Mock()
    monkeypatch.setattr(persistence, "connect_to", lambda **kwargs: clients)
    describe = clients.cloudwatch.describe_alarms
    for alarms in ([], [{"AlarmArn": "changed"}]):
        describe.return_value = {"MetricAlarms": alarms}
        with pytest.raises(ValidationError, match="Requests"):
            reader.validate(store.stacks_v2[stack.stack_id])
    describe.return_value = {"MetricAlarms": [{"AlarmArn": "saved"}]}
    reader.validate(store.stacks_v2[stack.stack_id])
    describe.assert_called_with(AlarmNames=["requests"])


@pytest.mark.parametrize(
    "kind,method,collection,key",
    [
        ("VPC", "describe_vpcs", "Vpcs", "VpcId"),
        ("Subnet", "describe_subnets", "Subnets", "SubnetId"),
        ("RouteTable", "describe_route_tables", "RouteTables", "RouteTableId"),
        ("SecurityGroup", "describe_security_groups", "SecurityGroups", "GroupId"),
    ],
)
def test_restored_ec2_reference(stack, tmp_path, monkeypatch, kind, method, collection, key):
    from unittest.mock import Mock

    from localstack.services.cloudformation.v2 import persistence

    props = {key: "resource", "VpcId": "parent"}
    stack.resolved_resources["Network"] = {"Type": f"AWS::EC2::{kind}", "Properties": props}
    reader, store = restore(stack, tmp_path)
    clients = Mock()
    monkeypatch.setattr(persistence, "connect_to", lambda **kwargs: clients)
    describe = getattr(clients.ec2, method)
    for resources in ([], [{**props, "VpcId": "other"}]):
        describe.return_value = {collection: resources}
        with pytest.raises(ValidationError, match="Network"):
            reader.validate(store.stacks_v2[stack.stack_id])
    describe.return_value = {collection: [props]}
    reader.validate(store.stacks_v2[stack.stack_id])


@pytest.mark.parametrize(
    "kind,props,method,collection,record",
    [
        (
            "NetworkAcl",
            {"Id": "acl", "VpcId": "vpc"},
            "describe_network_acls",
            "NetworkAcls",
            {"NetworkAclId": "acl", "VpcId": "vpc"},
        ),
        (
            "NatGateway",
            {"NatGatewayId": "nat", "SubnetId": "subnet", "AllocationId": "address"},
            "describe_nat_gateways",
            "NatGateways",
            {
                "NatGatewayId": "nat",
                "SubnetId": "subnet",
                "State": "available",
                "NatGatewayAddresses": [{"AllocationId": "address"}],
            },
        ),
        (
            "SubnetRouteTableAssociation",
            {"Id": "association", "SubnetId": "subnet", "RouteTableId": "table"},
            "describe_route_tables",
            "RouteTables",
            {"Associations": [{"RouteTableAssociationId": "association", "SubnetId": "subnet"}]},
        ),
        (
            "VPCGatewayAttachment",
            {"VpcId": "vpc", "InternetGatewayId": "gateway"},
            "describe_internet_gateways",
            "InternetGateways",
            {"Attachments": [{"VpcId": "vpc"}]},
        ),
    ],
)
def test_restored_routing_dependency(
    stack, tmp_path, monkeypatch, kind, props, method, collection, record
):
    from unittest.mock import Mock

    from localstack.services.cloudformation.v2 import persistence

    stack.resolved_resources["Network"] = {"Type": f"AWS::EC2::{kind}", "Properties": props}
    reader, store = restore(stack, tmp_path)
    clients = Mock()
    monkeypatch.setattr(persistence, "connect_to", lambda **kwargs: clients)
    describe = getattr(clients.ec2, method)
    describe.return_value = {collection: [record]}
    reader.validate(store.stacks_v2[stack.stack_id])
    describe.return_value = {collection: []}
    with pytest.raises(ValidationError, match="Network"):
        reader.validate(store.stacks_v2[stack.stack_id])


def test_restored_kinesis_reference(stack, tmp_path, monkeypatch):
    from unittest.mock import Mock

    from localstack.services.cloudformation.v2 import persistence

    stack.resolved_resources["Events"] = {
        "Type": "AWS::Kinesis::Stream",
        "Properties": {"Name": "events", "Arn": "saved"},
    }
    reader, store = restore(stack, tmp_path)
    clients = Mock()
    monkeypatch.setattr(persistence, "connect_to", lambda **kwargs: clients)
    describe = clients.kinesis.describe_stream_summary
    describe.return_value = {"StreamDescriptionSummary": {"StreamARN": "changed"}}
    with pytest.raises(ValidationError, match="Events"):
        reader.validate(store.stacks_v2[stack.stack_id])
    describe.return_value = {"StreamDescriptionSummary": {"StreamARN": "saved"}}
    reader.validate(store.stacks_v2[stack.stack_id])
    describe.assert_called_with(StreamName="events")
