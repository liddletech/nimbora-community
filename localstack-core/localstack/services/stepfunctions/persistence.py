"""Checkpoint Step Functions definitions and execution records, never live workers."""

from datetime import UTC, datetime
from pathlib import Path

from localstack import config
from localstack.aws.api.stepfunctions import ExecutionStatus, StateMachineType
from localstack.services.plugins import Service
from localstack.services.stepfunctions.asl.eval.event.logging import CloudWatchLoggingConfiguration
from localstack.services.stepfunctions.backend.alias import Alias
from localstack.services.stepfunctions.backend.execution import Execution
from localstack.services.stepfunctions.backend.models import SFNStore, sfn_stores
from localstack.services.stepfunctions.backend.state_machine import (
    StateMachineInstance,
    StateMachineRevision,
    StateMachineVersion,
    TagManager,
)
from localstack.services.stepfunctions.provider import StepFunctionsProvider
from localstack.state.persistence import RegionalSnapshot, persist_mutations, service_snapshot


def dump_machine(machine: StateMachineInstance) -> dict:
    data = {
        key: getattr(machine, key)
        for key in (
            "name",
            "arn",
            "definition",
            "role_arn",
            "sm_type",
            "logging_config",
            "tracing_config",
            "revision_id",
            "tags",
        )
    }
    data["create_date"] = machine.create_date.isoformat()
    if isinstance(machine, StateMachineRevision):
        data.update(
            versions=list(machine.versions.items()),
            counter=machine._version_number,
            current_tags=machine.tag_manager.to_tag_list(),
        )
    elif isinstance(machine, StateMachineVersion):
        data.update(
            version=machine.version, description=machine.description, arn=machine.source_arn
        )
    return data


def load_machine(data: dict) -> StateMachineInstance:
    logging_config = data["logging_config"] or {}
    revision = StateMachineRevision(
        name=data["name"],
        arn=data["arn"],
        definition=data["definition"],
        role_arn=data["role_arn"],
        sm_type=StateMachineType(data["sm_type"]),
        tags=data["tags"],
        tracing_config=data["tracing_config"],
        create_date=datetime.fromisoformat(data["create_date"]),
        logging_config=logging_config,
        cloud_watch_logging_configuration=CloudWatchLoggingConfiguration.from_logging_configuration(
            data["arn"], logging_config
        ),
    )
    revision.revision_id = data["revision_id"]
    if "version" in data:
        version = StateMachineVersion(revision, data["version"], data["description"])
        version.create_date = revision.create_date
        return version
    revision.versions.update(data["versions"])
    revision._version_number = data["counter"]
    revision.tag_manager = TagManager()
    revision.tag_manager.add_all(data["current_tags"])
    return revision


def dump_execution(item: Execution) -> dict:
    data = {
        key: getattr(item, key)
        for key in (
            "name",
            "role_arn",
            "exec_arn",
            "account_id",
            "region_name",
            "input_data",
            "trace_header",
            "state_machine_alias_arn",
            "exec_status",
            "output",
            "error",
            "cause",
        )
    }
    data["start_date"] = item.start_date.isoformat()
    data["stop_date"] = item.stop_date.isoformat() if item.stop_date else None
    data["machine"] = dump_machine(item.state_machine)
    data["history"] = [
        dict(event, timestamp=event["timestamp"].isoformat())
        for event in item.to_history_output()["events"]
    ]
    return data


def load_execution(data: dict) -> Execution:
    machine = load_machine(data["machine"])
    item = Execution(
        name=data["name"],
        sm_type=machine.sm_type,
        role_arn=data["role_arn"],
        exec_arn=data["exec_arn"],
        account_id=data["account_id"],
        region_name=data["region_name"],
        input_data=data["input_data"],
        trace_header=data["trace_header"],
        state_machine_alias_arn=data["state_machine_alias_arn"],
        state_machine=machine,
        start_date=datetime.fromisoformat(data["start_date"]),
        cloud_watch_logging_session=None,
        activity_store={},
    )
    item.output = data["output"]
    item.error = data["error"]
    item.cause = data["cause"]
    item.stop_date = datetime.fromisoformat(data["stop_date"]) if data["stop_date"] else None
    item.exec_status = ExecutionStatus(data["exec_status"] or "RUNNING")
    history = [
        dict(event, timestamp=datetime.fromisoformat(event["timestamp"]))
        for event in data["history"]
    ]
    if item.exec_status == ExecutionStatus.RUNNING:
        item.exec_status = ExecutionStatus.ABORTED
        item.stop_date = datetime.now(UTC)
        item.error = "ExecutionInterrupted"
        item.cause = "Execution interrupted by emulator restart"
        previous = history[-1]["id"] if history else 0
        history.append(
            {
                "timestamp": item.stop_date,
                "id": previous + 1,
                "previousEventId": previous,
                "type": "ExecutionAborted",
                "executionAbortedEventDetails": {"error": item.error, "cause": item.cause},
            }
        )
    item.restored_history = history
    return item


def dump_store(store: SFNStore) -> dict:
    if not (store.state_machines or store.executions or store.aliases):
        return {}
    aliases = []
    for alias in list(store.aliases.values()):
        record = alias.to_description()
        for field in ("creationDate", "updateDate"):
            if field in record:
                record[field] = record[field].isoformat()
        aliases.append(record)
    return {
        "machines": [dump_machine(m) for m in list(store.state_machines.values())],
        "aliases": aliases,
        "executions": [
            dump_execution(e)
            for e in list(store.executions.values())
            if e.sm_type == StateMachineType.STANDARD
        ],
    }


def load_store(store: SFNStore, data: dict) -> bool:
    interrupted = False
    for record in data["machines"]:
        machine = load_machine(record)
        store.state_machines[machine.arn] = machine
    for record in data["aliases"]:
        arn = record["stateMachineAliasArn"]
        base = arn.rsplit(":", 1)[0]
        alias = Alias(
            base, record["name"], record.get("description"), record["routingConfiguration"]
        )
        alias.create_date = datetime.fromisoformat(record["creationDate"])
        alias.update_date = (
            datetime.fromisoformat(record["updateDate"]) if record.get("updateDate") else None
        )
        store.aliases[arn] = alias
        if base in store.state_machines:
            store.state_machines[base].aliases.add(alias)
    for record in data["executions"]:
        interrupted |= record["exec_status"] in (None, ExecutionStatus.RUNNING)
        execution = load_execution(record)
        store.executions[execution.exec_arn] = execution
    return interrupted


def enable_persistence(service: Service, provider: StepFunctionsProvider) -> None:
    interrupted = False

    def restore(store: SFNStore, data: dict) -> None:
        nonlocal interrupted
        interrupted |= load_store(store, data)

    state = RegionalSnapshot(
        service_snapshot(Path(config.dirs.data) / "stepfunctions" / "state.json"),
        sfn_stores,
        dump_store,
        restore,
    )
    state.load()
    if interrupted:
        state.save()
    provider.save_execution = state.save
    table = service.skeleton.dispatch_table
    operations = {
        name
        for name in table
        if "StateMachine" in name and name.startswith(("Create", "Update", "Publish", "Delete"))
    }
    operations.update({"StartExecution", "StopExecution", "TagResource", "UntagResource"})
    persist_mutations(table, operations, state.save)
