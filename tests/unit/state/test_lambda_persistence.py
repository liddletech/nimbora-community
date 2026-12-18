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
