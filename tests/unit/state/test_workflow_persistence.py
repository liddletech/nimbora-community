import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from moto.apigateway.models import RestAPI

from localstack.services.events.models import EventBus, Rule
from localstack.services.stepfunctions.backend.execution import Execution
from localstack.services.stepfunctions.backend.state_machine import StateMachineRevision
from localstack.utils.tagging import TaggingService


@pytest.fixture
def bus(state_region_name, state_account_id):
    bus = EventBus("orders", state_region_name, state_account_id)
    rule = Rule(
        "notify",
        bus.region,
        bus.account_id,
        event_bus_name=bus.name,
        event_pattern='{"source":["test"]}',
        targets={"demo": {"Id": "demo", "Arn": "target"}},
    )
    bus.rules[rule.name] = rule
    return bus


def test_bus_reconnects_targets(bus):
    from localstack.services.events.persistence import dump_store, load_store

    store = SimpleNamespace(event_buses={bus.name: bus}, TAGS=TaggingService())
    store.TAGS.tag_resource(bus.arn, [{"Key": "env", "Value": "test"}])
    state = json.loads(json.dumps(dump_store(store)))
    provider = MagicMock()
    store.event_buses.clear()
    store.TAGS.tags.clear()
    load_store(provider, store, state)
    restored = store.event_buses[bus.name]
    assert restored == bus
    assert store.TAGS.tags[bus.arn] == {"env": "test"}
    provider.create_target_sender.assert_called_once_with(
        {"Id": "demo", "Arn": "target"},
        bus.rules["notify"].arn,
        "notify",
        bus.region,
        bus.account_id,
    )


@pytest.fixture
def execution(state_account_id, state_region_name):
    machine = StateMachineRevision("flow", "machine", "{}", "role", {}, None)
    item = Execution(
        "run",
        machine.sm_type,
        "role",
        "run",
        state_account_id,
        state_region_name,
        machine,
        datetime.now(UTC),
        None,
        {},
        input_data={"test": True},
    )
    item.exec_status = "RUNNING"
    return item


def test_interrupted_execution_never_restarts(execution):
    from localstack.services.stepfunctions.persistence import dump_execution, load_execution

    restored = load_execution(json.loads(json.dumps(dump_execution(execution))))
    assert restored.exec_status == "ABORTED"
    assert restored.exec_worker is None
    assert restored.to_history_output()["events"][-1]["type"] == "ExecutionAborted"
    assert restored.to_describe_output()["input"] == '{"test":true}'


@pytest.fixture
def api(state_account_id, state_region_name):
    return RestAPI("demo", state_account_id, state_region_name, "orders", "test")


def test_gateway_restores_resource_identity(api):
    from localstack.services.apigateway.persistence import decode, encode

    restored = decode(json.loads(json.dumps(encode(api))))
    assert restored.default is restored.resources[api.root_resource_id]
    assert restored.default.integration_parsers["HTTP"]
    assert restored.id == api.id


@pytest.fixture
def machine_store(execution):
    from localstack.services.stepfunctions.backend.alias import Alias

    machine = execution.state_machine
    machine.tag_manager.add_all([{"key": "team", "value": "demo"}])
    version = machine.create_version("first")
    alias = Alias(
        machine.arn, "live", "routing", [{"stateMachineVersionArn": version.arn, "weight": 100}]
    )
    machine.aliases.add(alias)
    return SimpleNamespace(
        state_machines={machine.arn: machine, version.arn: version},
        aliases={alias.state_machine_alias_arn: alias},
        executions={},
    )


def test_versions_aliases_and_current_tags(machine_store):
    from localstack.services.stepfunctions.persistence import dump_store, load_store

    restored = SimpleNamespace(state_machines={}, aliases={}, executions={})
    load_store(restored, json.loads(json.dumps(dump_store(machine_store))))
    machine = restored.state_machines["machine"]
    assert machine.tag_manager.to_tag_list() == [{"key": "team", "value": "demo"}]
    assert machine.versions == machine_store.state_machines["machine"].versions
    assert restored.aliases["machine:live"].sample() == "machine:1"
    assert restored.state_machines["machine:1"].description == "first"
    assert restored.aliases["machine:live"] in machine.aliases


def test_history_is_independent_of_reads(execution):
    from localstack.services.stepfunctions.persistence import dump_execution, load_execution

    restored = load_execution(json.loads(json.dumps(dump_execution(execution))))
    restored.to_history_output()["events"].clear()
    saved = load_execution(json.loads(json.dumps(dump_execution(restored))))
    assert len(saved.to_history_output()["events"]) == 1
    assert saved.stop_date == restored.stop_date


def test_gateway_user_values_cannot_select_a_model():
    from localstack.services.apigateway.persistence import decode, encode

    value = {"template": ["RestAPI", {"name": "ordinary JSON"}]}
    assert decode(json.loads(json.dumps(encode(value)))) == value
    with pytest.raises(KeyError):
        decode(["UnknownModel", {}])


@pytest.mark.parametrize("name", ["events", "apigateway", "stepfunctions"])
def test_strict_backup_requires_mirror(tmp_path, name):
    from localstack.state.backup import backup
    from localstack.state.snapshot_io import JsonSnapshot, SnapshotCorrupt

    root = tmp_path / "state"
    path = root / name / "state.json"
    JsonSnapshot(path).save({})
    path.with_suffix(".json.mirror").unlink()
    with pytest.raises(SnapshotCorrupt):
        backup(root, tmp_path / "copy", strict=True)


def test_disabled_schedule_is_restored_without_running(bus, monkeypatch):
    from localstack.services.events.persistence import dump_store, load_store
    from localstack.services.events.scheduler import JobScheduler

    scheduler = JobScheduler()
    monkeypatch.setattr(JobScheduler, "_instance", scheduler)
    rule = bus.rules["notify"]
    rule.event_pattern = None
    rule.schedule_expression = "rate(5 minutes)"
    rule.state = "DISABLED"
    store = SimpleNamespace(event_buses={bus.name: bus}, TAGS=TaggingService())
    data = json.loads(json.dumps(dump_store(store)))
    provider = MagicMock()
    load_store(provider, store, data)
    assert len(scheduler.jobs) == 1
    assert not scheduler.jobs[0].is_enabled
    provider._get_scheduled_rule_job_function.return_value.assert_not_called()


def test_worker_completion_checkpoints_terminal_status(execution, monkeypatch):
    from localstack.services.stepfunctions.backend.execution import BaseExecutionWorkerCommunication

    comm = BaseExecutionWorkerCommunication(execution)

    def complete():
        execution.exec_status = "SUCCEEDED"

    monkeypatch.setattr(comm, "_reflect_execution_status", complete)
    publish = MagicMock()
    monkeypatch.setattr(execution, "publish_execution_status_change_event", publish)
    saves = []
    execution.save_execution = lambda: saves.append(execution.exec_status)
    comm.terminated()
    assert saves == ["SUCCEEDED"]
    publish.assert_called_once()
