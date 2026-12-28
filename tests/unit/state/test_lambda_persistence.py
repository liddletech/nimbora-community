import json
from dataclasses import replace

import pytest

from localstack.aws.api.lambda_ import State
from localstack.services.lambda_.invocation import lambda_models as m
from localstack.services.lambda_.invocation.models import LambdaStore
from localstack.services.lambda_.persistence import dump_store, load_store
from localstack.services.stores import AccountRegionBundle
from localstack.utils.aws.arns import iam_role_arn


@pytest.fixture
def function_store(state_account_id, state_region_name):
    store = AccountRegionBundle("lambda", LambdaStore)[state_account_id][state_region_name]
    identifier = m.VersionIdentifier("demo", "$LATEST", state_region_name, state_account_id)
    code = m.S3Code(
        "demo-id",
        state_account_id,
        f"awslambda-{state_region_name}-tasks",
        f"snapshots/{state_account_id}/demo-id",
        None,
        "digest",
        123,
    )
    config = m.VersionFunctionConfiguration(
        description="test",
        role=iam_role_arn("worker", state_account_id, state_region_name),
        timeout=5,
        runtime="python3.12",
        memory_size=128,
        handler="index.handler",
        package_type="Zip",
        environment={"MODE": "demo"},
        architectures=["x86_64"],
        internal_revision="abc",
        ephemeral_storage=m.LambdaEphemeralStorage(512),
        snap_start=None,
        tracing_config_mode="PassThrough",
        code=code,
        last_modified="date",
        state=m.VersionState(State.Active),
    )
    fn = m.Function("demo", next_version=2)
    fn.versions["$LATEST"] = m.FunctionVersion(identifier, config)
    fn.versions["1"] = m.FunctionVersion(replace(identifier, qualifier="1"), config)
    fn.aliases["live"] = m.VersionAlias("1", "live", "example")
    fn.permissions["live"] = m.FunctionResourcePolicy(
        m.ResourcePolicy("2012-10-17", "default", [{"Sid": "demo"}])
    )
    store.functions["demo"] = fn
    store.tags.update_tags(identifier.unqualified_arn(), {"env": "test"})
    return store


def test_function_round_trip(function_store, state_account_id, state_region_name):
    data = json.loads(json.dumps(dump_store(function_store)))
    target = AccountRegionBundle("lambda", LambdaStore)[state_account_id][state_region_name]
    load_store(target, data)
    old = function_store.functions["demo"]
    fn = target.functions["demo"]
    assert fn.instance_id != old.instance_id
    assert fn.next_version == 2
    assert fn.aliases == old.aliases
    assert fn.permissions == old.permissions
    assert fn.latest().config.role == old.latest().config.role
    assert fn.latest().config.environment == {"MODE": "demo"}
    assert fn.latest().config.state.state == State.Pending
    assert fn.latest().config.code is fn.versions["1"].config.code
    assert target.tags.get_tags(fn.latest().id.unqualified_arn()) == {"env": "test"}


def test_deleting_versions_are_not_restored(function_store):
    fn = function_store.functions["demo"]
    for qualifier in ["1", "$LATEST"]:
        version = fn.versions[qualifier]
        fn.versions[qualifier] = replace(
            version, config=replace(version.config, state=m.VersionState(State.Deleting))
        )
        data = dump_store(function_store)
        if qualifier == "1":
            assert not data["demo"]["aliases"]
            assert "1" not in data["demo"]["versions"]
    assert not data


def test_excludes_host_paths(function_store):
    fn = function_store.functions["demo"]
    latest = fn.latest()
    fn.versions["$LATEST"] = replace(
        latest, config=replace(latest.config, code=m.HotReloadingCode("/local/demo"))
    )
    assert dump_store(function_store) == {}


@pytest.mark.parametrize("field", ["id", "s3_bucket"])
def test_rejects_unsafe_cache_path(function_store, field):
    data = dump_store(function_store)
    data["demo"]["versions"]["1"]["code"][field] = "../outside"
    with pytest.raises(ValueError, match="archive path"):
        load_store(function_store, data)


def test_encrypted_deferred_snapshot(function_store, tmp_path, monkeypatch):
    import os

    from localstack.state.persistence import DeferredSnapshot

    key = tmp_path / "key"
    key.write_bytes(os.urandom(32))
    monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(key))
    path = tmp_path / "lambda" / "state.json"
    snapshot = DeferredSnapshot(path, "MANUAL", 0)
    fn = function_store.functions["demo"]
    fn.latest().config.environment["MODE"] = "synthetic-value"
    snapshot.save(dump_store(function_store))
    fn.latest().config.environment["MODE"] = "changed"
    assert not path.exists()
    assert snapshot.flush()
    assert b"synthetic-value" not in path.read_bytes()
    assert (
        snapshot.load()["demo"]["versions"]["$LATEST"]["environment"]["MODE"] == "synthetic-value"
    )


@pytest.mark.parametrize("provider", ["lambda_", "lambda_asf", "lambda_v2"])
def test_disabled_persistence_skips_lambda_snapshot(monkeypatch, provider):
    from localstack import config
    from localstack.services import providers
    from localstack.services.lambda_ import persistence

    monkeypatch.setattr(config, "PERSISTENCE", False)
    monkeypatch.setattr(
        persistence, "enable_persistence", lambda *args: pytest.fail("unexpected snapshot")
    )
    service = getattr(providers, provider).factory().create_service()
    assert persistence.MUTATIONS <= service.skeleton.dispatch_table.keys()


@pytest.fixture
def sqs_mapping(function_store, state_account_id, state_region_name):
    from datetime import datetime
    from uuid import uuid4

    from localstack.utils.aws.arns import lambda_event_source_mapping_arn, sqs_queue_arn

    uid = str(uuid4())
    arn = lambda_event_source_mapping_arn(uid, state_account_id, state_region_name)
    mapping = {
        "UUID": uid,
        "FunctionArn": function_store.functions["demo"].latest().id.unqualified_arn() + ":live",
        "EventSourceMappingArn": arn,
        "EventSourceArn": sqs_queue_arn("orders", state_account_id, state_region_name),
        "BatchSize": 5,
        "MaximumBatchingWindowInSeconds": 2,
        "FunctionResponseTypes": ["ReportBatchItemFailures"],
        "FilterCriteria": {"Filters": [{"Pattern": '{"body":{"kind":["order"]}}'}]},
        "State": "Updating",
        "LastModified": datetime.now(),
    }
    function_store.event_source_mappings[uid] = mapping
    function_store.tags.update_tags(arn, {"stage": "test"})
    return mapping


@pytest.mark.parametrize("enabled", [False, True])
def test_sqs_mapping_round_trip(
    function_store, sqs_mapping, enabled, state_account_id, state_region_name
):
    from types import SimpleNamespace

    uid = sqs_mapping["UUID"]
    workers = {uid: SimpleNamespace(enabled=enabled)}
    data = json.loads(json.dumps(dump_store(function_store, workers)))
    target = AccountRegionBundle("lambda", LambdaStore)[state_account_id][state_region_name]
    load_store(target, data)
    restored = target.event_source_mappings[uid]
    assert restored == {**sqs_mapping, "State": "Enabled" if enabled else "Disabled"}
    assert target.tags.get_tags(restored["EventSourceMappingArn"]) == {"stage": "test"}


def test_exclude_removed_or_non_sqs_mapping(function_store, sqs_mapping):
    assert not dump_store(function_store, {})["demo"].get("mappings")
    sqs_mapping["EventSourceArn"] = sqs_mapping["EventSourceArn"].replace(":sqs:", ":kinesis:")
    assert not dump_store(function_store)["demo"].get("mappings")


def test_invalid_mapping_target(function_store, sqs_mapping):
    from localstack.state.snapshot_io import SnapshotCorrupt

    data = dump_store(function_store)
    record = data["demo"]["mappings"][sqs_mapping["UUID"]]
    record["config"]["FunctionArn"] += "-missing"
    with pytest.raises(SnapshotCorrupt):
        load_store(function_store, data)


@pytest.mark.parametrize("enabled", [False, True])
def test_restore_registers_one_worker(monkeypatch, sqs_mapping, function_store, enabled):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from localstack.services.lambda_ import provider

    factory = Mock()
    monkeypatch.setattr(provider, "EsmWorkerFactory", factory)
    version = function_store.functions["demo"].versions["1"]
    monkeypatch.setattr(provider, "get_function_version_from_arn", lambda arn: version)
    owner = SimpleNamespace(esm_workers={})
    sqs_mapping["State"] = "Enabled" if enabled else "Disabled"
    for _ in range(2):
        provider.LambdaProvider.restore_event_source_mapping(owner, sqs_mapping)
    factory.assert_called_once_with(sqs_mapping, version.config.role, enabled)
    worker = factory.return_value.get_esm_worker.return_value
    factory.return_value.get_esm_worker.assert_called_once_with(restoring=True)
    worker.create.assert_called_once_with()
    assert owner.esm_workers == {sqs_mapping["UUID"]: worker}


@pytest.mark.parametrize(
    "field,value",
    [
        ("BatchSize", 0),
        ("State", "Updating"),
        ("EventSourceArn", "not-a-queue"),
        ("FilterCriteria", {"Filters": [{"Pattern": "{"}]}),
    ],
)
def test_strict_mapping_validation(
    function_store, sqs_mapping, field, value, state_region_name, state_account_id
):
    from localstack.state.backup import _lambda_archives
    from localstack.state.snapshot_io import SnapshotCorrupt

    data = dump_store(function_store)
    data["demo"]["mappings"][sqs_mapping["UUID"]]["config"][field] = value
    with pytest.raises(SnapshotCorrupt):
        _lambda_archives({state_account_id: {state_region_name: data}})


@pytest.mark.parametrize("enabled", [False, True])
def test_restored_sqs_client_created_only_when_polling(
    monkeypatch, function_store, sqs_mapping, enabled
):
    from unittest.mock import Mock

    from localstack.services.lambda_.event_source_mapping import esm_worker
    from localstack.services.lambda_.event_source_mapping.esm_worker_factory import EsmWorkerFactory

    version = function_store.functions["demo"].versions["1"]
    monkeypatch.setattr(esm_worker, "get_function_version_from_arn", lambda arn: version)
    monkeypatch.setattr(
        esm_worker, "lambda_stores", {version.id.account: {version.id.region: function_store}}
    )
    factory = EsmWorkerFactory(sqs_mapping, version.config.role, enabled)
    make_poller = Mock()
    monkeypatch.setattr(factory, "_create_poller", make_poller)
    worker = factory.get_esm_worker(restoring=True)
    make_poller.assert_not_called()
    if not enabled:
        worker.create()
        make_poller.assert_not_called()
        assert worker.current_state == "Disabled"
        return
    make_poller.return_value.poll_events.side_effect = worker.stop_for_shutdown
    worker.poller_loop()
    make_poller.assert_called_once_with()
    make_poller.return_value.poll_events.assert_called_once_with()
    make_poller.return_value.close.assert_called_once_with()
