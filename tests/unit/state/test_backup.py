import pytest

from localstack.state.backup import backup, restore, verify


@pytest.fixture
def state(tmp_path):
    root = tmp_path / "state"
    for name in ("s3/example/blob", "ssm/parameters.json", "dynamodb/items.db"):
        path = root / name
        path.parent.mkdir(parents=True)
        path.write_bytes(b"example")
    return root


def test_offline_roundtrip(state, tmp_path):
    target = tmp_path / "backup"
    backup(state, target)
    verify(target)
    recovered = tmp_path / "restored"
    restore(target, recovered)
    for source in state.rglob("*"):
        if source.is_file():
            assert (recovered / source.relative_to(state)).read_bytes() == source.read_bytes()
    with pytest.raises(FileExistsError):
        restore(target, state)
    with pytest.raises(FileExistsError):
        backup(state, target)


def test_corrupt_backup_never_published(state, tmp_path):
    target = tmp_path / "backup"
    backup(state, target)
    (target / "state" / "dynamodb" / "items.db").write_bytes(b"changed")
    with pytest.raises(ValueError, match="integrity"):
        restore(target, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()


def test_reject_nested_destination_and_symlinks(state, tmp_path):
    with pytest.raises(ValueError):
        backup(state, state / "nested")
    (state / "link").symlink_to(tmp_path)
    with pytest.raises(ValueError):
        backup(state, tmp_path / "backup")


def test_retention_preserves_manual_and_unrelated_directories(tmp_path):
    from localstack.state.scheduled import BackupScheduler

    source = tmp_path / "state"
    source.mkdir()
    value = source / "value"
    value.write_text("first")
    scheduler = BackupScheduler(source, interval=60, retention=2)
    manual = scheduler.root / "manual"
    backup(source, manual)
    first = scheduler.run_once()
    link = scheduler.root / "scheduled-20990101T000000000000Z"
    link.symlink_to(manual, target_is_directory=True)
    value.write_text("second")
    second = scheduler.run_once()
    value.write_text("third")
    third = scheduler.run_once()
    assert not first.exists()
    assert link.is_symlink()
    for retained in (manual, second, third):
        verify(retained)
    restore(second, tmp_path / "restored")
    assert (tmp_path / "restored/value").read_text() == "second"


def test_unstable_copy_preserves_last_backup(tmp_path, monkeypatch):
    from localstack.state import backup as module
    from localstack.state.scheduled import BackupScheduler

    source = tmp_path / "state"
    source.mkdir()
    scheduler = BackupScheduler(source, interval=60, retention=1)
    assert scheduler.run_once() is None
    value = source / "value"
    value.write_text("first")
    first = scheduler.run_once()
    copy = module._copy

    def change_during_copy(*args):
        copy(*args)
        value.write_text("changed")

    monkeypatch.setattr(module, "_copy", change_during_copy)
    with pytest.raises(ValueError, match="changed"):
        scheduler.run_once()
    assert list(scheduler.root.iterdir()) == [first]
    verify(first)


@pytest.mark.parametrize("interval,retention", [(0, 1), (-1, 1), (1, 0), (1, -1)])
def test_invalid_schedule(tmp_path, interval, retention):
    from localstack.state.scheduled import BackupScheduler

    with pytest.raises(ValueError):
        BackupScheduler(tmp_path, interval=interval, retention=retention)


def test_scheduled_backup_rejects_torn_snapshot(tmp_path):
    from localstack.state.scheduled import BackupScheduler

    source = tmp_path / "state"
    source.mkdir()
    scheduler = BackupScheduler(source, interval=60, retention=1)
    primary = source / "state.json"
    primary.write_text("initial")
    mirror = source / "state.json.mirror"
    mirror.write_bytes(primary.read_bytes())
    first = scheduler.run_once()
    primary.write_text("changed")
    with pytest.raises(ValueError, match="mirror"):
        scheduler.run_once()
    verify(first)
    mirror.write_bytes(primary.read_bytes())
    verify(scheduler.run_once())
    assert not first.exists()


def test_invalid_database_never_rotates_good_copy(tmp_path):
    import sqlite3
    from contextlib import closing

    from localstack.state.scheduled import BackupScheduler

    source = tmp_path / "state"
    database = source / "dynamodb" / "items.db"
    database.parent.mkdir(parents=True)
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("CREATE TABLE items (name TEXT)")
    scheduler = BackupScheduler(source, interval=60, retention=1)
    first = scheduler.run_once()
    database.write_bytes(b"damaged")
    with pytest.raises(sqlite3.DatabaseError):
        scheduler.run_once()
    verify(first)


@pytest.mark.parametrize("damage", ["missing", "both", "checksum"])
def test_bad_snapshot_preserves_last_good_backup(tmp_path, monkeypatch, damage):
    from localstack.state import scheduled
    from localstack.state.snapshot_io import JsonSnapshot

    source = tmp_path / "state"
    scheduler = scheduled.BackupScheduler(source, interval=60, retention=1)
    monkeypatch.setattr(scheduled, "_scheduler", scheduler)
    snapshot = JsonSnapshot(source / "logs" / "state.json")
    snapshot.save({"message": "synthetic"})
    first = scheduler.run_once()
    if damage == "missing":
        snapshot.mirror.unlink()
    else:
        damaged = (
            b"{"
            if damage == "both"
            else snapshot.path.read_bytes().replace(b"synthetic", b"changed")
        )
        snapshot.path.write_bytes(damaged)
        snapshot.mirror.write_bytes(damaged)
    with pytest.raises(ValueError):
        scheduler.run_once()
    assert list(scheduler.root.iterdir()) == [first]
    status = scheduled.backup_status()
    assert status["last_error"] == "snapshot_integrity"
    assert status["failures"] == 1
    assert status["last_backup"] == first.name
    assert str(tmp_path) not in str(status)
    snapshot.save({"message": "recovered"})
    scheduler.run_once()
    assert scheduled.backup_status()["last_error"] is None


def test_strict_restore_checks_key_before_publishing(tmp_path, monkeypatch):
    import os

    from localstack.state.snapshot_io import JsonSnapshot

    key = tmp_path / "key"
    original = os.urandom(32)
    key.write_bytes(original)
    monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(key))
    source = tmp_path / "state"
    JsonSnapshot(source / "iam" / "state.json").save({"user": "demo"})
    target = tmp_path / "backup"
    backup(source, target, strict=True)
    key.write_bytes(os.urandom(32))
    verify(target)
    with pytest.raises(ValueError, match="authentication"):
        restore(target, tmp_path / "restored", strict=True)
    assert not (tmp_path / "restored").exists()
    key.write_bytes(original)
    restore(target, tmp_path / "restored", strict=True)


@pytest.mark.parametrize("body", [None, b"damaged"])
def test_strict_backup_rejects_missing_or_changed_s3_file(tmp_path, body):
    import hashlib

    from localstack.state.snapshot_io import JsonSnapshot

    source = tmp_path / "state"
    bucket = source / "s3" / "demo"
    digest = hashlib.sha256(b"original").hexdigest()
    JsonSnapshot(bucket / "metadata.json").save({"objects": [{"file": digest}], "uploads": []})
    if body is not None:
        (bucket / digest).write_bytes(body)
    with pytest.raises(ValueError, match="S3"):
        backup(source, tmp_path / "backup", strict=True)
    assert not (tmp_path / "backup").exists()


def test_scheduled_backup_waits_for_stack_worker(tmp_path, state_account_id, state_region_name):
    from localstack.state.scheduled import BackupScheduler
    from localstack.state.snapshot_io import JsonSnapshot

    root = tmp_path / "state"
    snapshot = JsonSnapshot(root / "cloudformation" / "state.json")
    stack = {"status": "CREATE_COMPLETE"}
    state = {state_account_id: {state_region_name: {"stack": stack}}}
    snapshot.save(state)
    scheduler = BackupScheduler(root, interval=5, retention=1)
    good = scheduler.run_once()
    stack["status"] = "UPDATE_IN_PROGRESS"
    snapshot.save(state)
    with pytest.raises(ValueError, match="in progress"):
        scheduler.run_once()
    assert scheduler.last_error == "state_changed"
    verify(good, strict=True)
    stack["status"] = "UPDATE_COMPLETE"
    snapshot.save(state)
    verify(scheduler.run_once(), strict=True)
    assert not good.exists()


def test_strict_preserves_unrelated_json(tmp_path):
    root = tmp_path / "state"
    config = root / "custom" / "settings.json"
    config.parent.mkdir(parents=True)
    config.write_text("{}")
    backup(root, tmp_path / "copy", strict=True)
    assert verify(tmp_path / "copy", strict=True).keys() == {"custom/settings.json"}


def test_strict_detects_orphaned_lambda_version(tmp_path, state_account_id, state_region_name):
    from localstack.state.snapshot_io import JsonSnapshot

    source = tmp_path / "state"
    code = {"s3_bucket": "archive", "s3_key": "package"}
    function = {"versions": {"1": {"code": code, "layers": []}}}
    JsonSnapshot(source / "lambda" / "state.json").save(
        {state_account_id: {state_region_name: {"demo": function}}}
    )
    with pytest.raises(ValueError, match="Lambda"):
        backup(source, tmp_path / "copy", strict=True)


@pytest.mark.parametrize(
    "service,broken",
    [
        ("firehose", {"logs": {"kind": "HttpEndpointDestinationDescription"}}),
        ("dynamodbstreams", {"orders": {"label": "bad"}}),
        ("config", {"recorders": [], "channels": [], "rules": [{"ConfigRuleId": "broken"}]}),
        ("ecr", {"repositories": [{"name": "broken"}]}),
        ("servicediscovery", {"services": {"broken": {}}}),
        ("appconfig", {"applications": {"broken": {}}}),
        ("service-quotas", {"vpc": {"bad": 1}}),
        ("route53resolver", {"firewall_rules": {}}),
        ("apigateway", {"active": {"api": {"prod": "missing"}}, "deployments": {}}),
        ("events", {"buses": {"orders": {"rules": {"send": {"targets": {"a": {"Id": "b"}}}}}}}),
        ("stepfunctions", {"executions": [{"history": [{"id": 2}, {"id": 1}]}]}),
    ],
)
def test_invalid_workflow_preserves_backup(
    tmp_path, state_account_id, state_region_name, service, broken
):
    from localstack.state.scheduled import BackupScheduler
    from localstack.state.snapshot_io import JsonSnapshot, SnapshotCorrupt

    root = tmp_path / "state"
    snapshot = JsonSnapshot(root / service / "state.json")
    snapshot.save({})
    scheduler = BackupScheduler(root, interval=5, retention=1)
    good = scheduler.run_once()
    snapshot.save({state_account_id: {state_region_name: broken}})
    with pytest.raises(SnapshotCorrupt):
        scheduler.run_once()
    assert scheduler.last_error == "snapshot_integrity"
    verify(good, strict=True)
    backup(root, tmp_path / "copy")
    with pytest.raises(SnapshotCorrupt):
        verify(tmp_path / "copy", strict=True)
    target = tmp_path / "restored"
    with pytest.raises(SnapshotCorrupt):
        restore(tmp_path / "copy", target, strict=True)
    assert not target.exists()
