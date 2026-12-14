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
