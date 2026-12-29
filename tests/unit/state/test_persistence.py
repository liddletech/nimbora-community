import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest

from localstack.state.persistence import JsonSnapshot, persist_mutations


def test_atomic_snapshot(tmp_path: Path, monkeypatch):
    snapshot = JsonSnapshot(tmp_path / "test" / "state.json")
    assert snapshot.load() is None
    snapshot.save({"generation": 1})
    assert snapshot.path.stat().st_mode & 0o077 == 0

    def fail_replace(*args):
        raise OSError("replace failed")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="replace failed"):
        snapshot.save({"generation": 2})
    assert snapshot.load() == {"generation": 1}
    assert set(snapshot.path.parent.iterdir()) == {snapshot.path, snapshot.mirror}


@pytest.mark.parametrize("content", ["{", json.dumps({"version": 2, "state": {}})])
def test_unreadable_snapshot(tmp_path: Path, content: str):
    snapshot = JsonSnapshot(tmp_path / "state.json")
    snapshot.path.write_text(content)
    with pytest.raises(ValueError):
        snapshot.load()
    assert snapshot.path.read_text() == content


def test_save_successful_mutations_only():
    saved = []

    def write(context, request):
        if not request:
            raise ValueError
        return request

    table = {"write": write, "read": write}
    persist_mutations(table, {"write"}, lambda: saved.append(True))
    table["read"](None, {"key": "value"})
    with pytest.raises(ValueError):
        table["write"](None, {})
    assert not saved
    assert table["write"](None, {"key": "value"}) == {"key": "value"}
    assert saved == [True]


@pytest.mark.parametrize("damage", ["truncated", "edited", "missing"])
def test_recover_latest_commit(tmp_path, damage):
    snapshot = JsonSnapshot(tmp_path / "state.json")
    snapshot.save({"deleted": False})
    snapshot.save({"deleted": True})
    expected = snapshot.path.read_bytes()
    if damage == "truncated":
        snapshot.path.write_bytes(expected[:8])
    elif damage == "edited":
        content = json.loads(expected)
        content["state"]["deleted"] = False
        snapshot.path.write_text(json.dumps(content))
    else:
        snapshot.path.unlink()
    assert JsonSnapshot(snapshot.path).load() == {"deleted": True}
    assert snapshot.path.read_bytes() == expected


def test_unknown_version_never_rolls_back(tmp_path):
    snapshot = JsonSnapshot(tmp_path / "state.json")
    snapshot.save({"older": True})
    future = b'{"version": 999, "state": {}}'
    snapshot.path.write_bytes(future)
    with pytest.raises(ValueError, match="unsupported"):
        snapshot.load()
    assert snapshot.path.read_bytes() == future


def test_interrupted_mirror_update(tmp_path, monkeypatch):
    snapshot = JsonSnapshot(tmp_path / "state.json")
    snapshot.save({"revision": 1})
    original = os.replace

    def interrupt(src, dst):
        if dst == snapshot.mirror:
            raise OSError("interrupted")
        original(src, dst)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", interrupt)
        with pytest.raises(OSError):
            snapshot.save({"revision": 2})
    assert snapshot.load() == {"revision": 2}
    assert snapshot.path.read_bytes() == snapshot.mirror.read_bytes()


def test_both_copies_corrupt(tmp_path):
    snapshot = JsonSnapshot(tmp_path / "state.json")
    snapshot.save({"revision": 1})
    snapshot.path.write_bytes(b"{")
    snapshot.mirror.write_bytes(b"[]")
    with pytest.raises(ValueError):
        snapshot.load()
    assert snapshot.path.read_bytes() == b"{"
    assert snapshot.mirror.read_bytes() == b"[]"


def test_encrypted_snapshot_and_key_errors(tmp_path, monkeypatch):
    from cryptography.exceptions import InvalidTag

    path = tmp_path / "state.json"
    key = tmp_path / "key"
    key.write_bytes(os.urandom(32))
    monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(key))
    snapshot = JsonSnapshot(path)
    state = {"value": "synthetic-example"}
    snapshot.save(state)
    content = path.read_bytes()
    assert b"synthetic-example" not in content
    assert snapshot.mirror.read_bytes() == content
    assert JsonSnapshot(path).load() == state
    key.write_bytes(os.urandom(32))
    with pytest.raises(InvalidTag):
        JsonSnapshot(path).load()
    monkeypatch.delenv("PERSISTENCE_KEY_FILE")
    with pytest.raises(ValueError, match="PERSISTENCE_KEY_FILE"):
        JsonSnapshot(path).load()
    assert path.read_bytes() == snapshot.mirror.read_bytes() == content


def test_legacy_snapshot_upgrade(tmp_path):
    path = tmp_path / "state.json"
    path.write_text('{"version":1,"state":{"legacy":true}}')
    snapshot = JsonSnapshot(path)
    assert snapshot.load() == {"legacy": True}
    assert "sha256" in json.loads(path.read_bytes())
    assert path.read_bytes() == snapshot.mirror.read_bytes()


def test_concurrent_saves_keep_copies_consistent(tmp_path):
    snapshot = JsonSnapshot(tmp_path / "state.json")
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(snapshot.save, [{"revision": i} for i in range(64)]))
    assert snapshot.path.read_bytes() == snapshot.mirror.read_bytes()
    assert snapshot.load()["revision"] in range(64)


@pytest.mark.parametrize("strategy", ["SCHEDULED", "ON_SHUTDOWN", "MANUAL"])
def test_deferred_snapshot(tmp_path, strategy):
    from localstack.state.persistence import DeferredSnapshot

    path = tmp_path / "state.json"
    snapshot = DeferredSnapshot(path, strategy, 60)
    data = {"value": [1]}
    snapshot.save(data)
    data["value"].append(2)
    snapshot.save(data)
    data["value"].append(3)
    assert not path.exists()
    if strategy == "MANUAL":
        snapshot.shutdown()
        assert not path.exists()
        snapshot.flush()
    else:
        snapshot.shutdown()
    assert JsonSnapshot(path).load() == {"value": [1, 2]}
    assert not snapshot.pending


def test_scheduled_snapshot_retries(tmp_path, monkeypatch):
    from localstack.state.persistence import DeferredSnapshot

    path = tmp_path / "state.json"
    snapshot = DeferredSnapshot(path, "SCHEDULED", 0.05)
    failed = Event()
    completed = Event()
    write = snapshot._write

    def flaky_write(content):
        if not failed.is_set():
            failed.set()
            raise OSError("disk full")
        write(content)
        completed.set()

    monkeypatch.setattr(snapshot, "_write", flaky_write)
    try:
        snapshot.save({"value": 1})
        assert completed.wait(5)
        assert JsonSnapshot(path).load() == {"value": 1}
    finally:
        snapshot.shutdown()


def test_invalid_interval(tmp_path):
    from localstack.state.persistence import DeferredSnapshot

    with pytest.raises(ValueError, match="SNAPSHOT_FLUSH_INTERVAL"):
        DeferredSnapshot(tmp_path / "state.json", "SCHEDULED", 0)


def test_partial_flush_retries_only_failed_service(tmp_path, monkeypatch):
    from localstack.services.internal import PersistenceFlushResource, PersistenceResource
    from localstack.state import persistence

    snapshots = [
        persistence.DeferredSnapshot(tmp_path / service / "state.json", "MANUAL", 15)
        for service in ("ssm", "sns")
    ]
    monkeypatch.setattr(persistence, "deferred_snapshots", lambda: snapshots)
    for snapshot in snapshots:
        snapshot.save({"revision": 1})

    def fail(content):
        raise OSError("disk full")

    endpoint = PersistenceFlushResource()
    with monkeypatch.context() as patch:
        patch.setattr(snapshots[0], "_write", fail)
        response = endpoint.on_post(None)
        assert response.status_code == 500
        assert response.get_json() == {"flushed": ["sns"], "failed": ["ssm"]}
        assert PersistenceResource().on_get(None)["pending"] == ["ssm"]
    assert endpoint.on_post(None).get_json() == {"flushed": ["ssm"], "failed": []}
    assert endpoint.on_post(None).get_json() == {"flushed": [], "failed": []}


def test_encrypted_burst_seals_only_latest_revision(tmp_path, monkeypatch):
    from unittest.mock import Mock

    from localstack.state.persistence import DeferredSnapshot

    key = tmp_path / "key"
    key.write_bytes(os.urandom(32))
    monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(key))
    snapshot = DeferredSnapshot(tmp_path / "state.json", "MANUAL", 15)
    cipher = Mock(wraps=snapshot._cipher)
    monkeypatch.setattr(snapshot, "_cipher", cipher)
    for revision in range(10):
        snapshot.save({"revision": revision, "value": "café"})
    cipher.encrypt.assert_not_called()
    snapshot.flush()
    cipher.encrypt.assert_called_once()
    assert JsonSnapshot(snapshot.path).load() == {"revision": 9, "value": "café"}
    assert snapshot.path.read_bytes() == snapshot.mirror.read_bytes()


@pytest.fixture
def persistence_status(tmp_path, monkeypatch):
    from localstack import config
    from localstack.services.internal import PersistenceResource
    from localstack.state import persistence, snapshot_io

    monkeypatch.setattr(config, "PERSISTENCE", True)
    monkeypatch.setattr(config.dirs, "data", str(tmp_path))
    monkeypatch.setattr(snapshot_io, "_stats", {})
    monkeypatch.setattr(snapshot_io, "_service_stats", {})
    monkeypatch.setattr(persistence, "_deferred", {})
    return lambda: PersistenceResource().on_get(None)


def test_service_counters_and_disk_usage(tmp_path, persistence_status):
    from datetime import datetime

    first = JsonSnapshot(tmp_path / "ssm" / "parameters.json")
    first.save({"secret": "private-value"})
    first.path.write_bytes(b"{")
    first.load()
    db = tmp_path / "dynamodb" / "database.db"
    db.parent.mkdir()
    db.write_bytes(b"database")
    (db.parent / "link").symlink_to(first.path)
    (tmp_path / "sns").symlink_to(db.parent)
    status = persistence_status()
    services = status["services"]
    assert set(services) == {
        "ssm",
        "secretsmanager",
        "sns",
        "sqs",
        "s3",
        "dynamodb",
        "iam",
        "lambda",
        "logs",
        "cloudformation",
        "events",
        "stepfunctions",
        "apigateway",
        "kms",
        "acm",
        "route53",
        "ses",
        "scheduler",
        "cloudwatch",
        "ec2",
        "kinesis",
        "firehose",
        "dynamodbstreams",
        "config",
        "ecr",
        "servicediscovery",
        "appconfig",
        "service-quotas",
        "route53resolver",
    }
    ssm = services["ssm"]
    assert ssm["saves"] == ssm["loads"] == ssm["recoveries"] == 1
    assert ssm["last_snapshot_bytes"] == first.path.stat().st_size
    assert ssm["disk_bytes"] == 2 * ssm["last_snapshot_bytes"]
    assert ssm["last_save_ms"] >= 0
    assert datetime.fromisoformat(ssm["last_save_at"]).utcoffset().total_seconds() == 0
    assert services["dynamodb"]["disk_bytes"] == len(b"database")
    assert services["sns"]["disk_bytes"] == 0
    assert services["sns"]["saves"] == 0
    assert status["snapshots"]["recoveries"] == 1
    assert "private-value" not in json.dumps(status)


def test_service_pending_and_failed_flush(tmp_path, persistence_status, monkeypatch):
    from localstack.state import persistence

    path = tmp_path / "sqs" / "queues.json"
    snapshot = persistence.DeferredSnapshot(path, "MANUAL", 15)
    persistence._deferred[path] = snapshot
    snapshot.save({"messages": []})

    def disk_full(*args):
        raise OSError("full")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", disk_full)
        with pytest.raises(OSError):
            snapshot.flush()
    status = persistence_status()
    assert status["pending"] == ["sqs"]
    assert status["services"]["sqs"]["pending"]
    assert status["services"]["sqs"]["save_errors"] == 1
    assert status["services"]["sqs"]["last_save_at"] is None
    snapshot.flush()
    assert not persistence_status()["services"]["sqs"]["pending"]


def test_s3_statistics_group_buckets(tmp_path, persistence_status):
    from localstack.services.s3.persistence import BucketSnapshot

    for name in ("private-one", "private-two"):
        snapshot = BucketSnapshot(tmp_path / "s3" / name, None)
        snapshot.metadata.save({"name": name})
        (snapshot.directory / "blob").write_bytes(b"object")
    status = persistence_status()
    s3 = status["services"]["s3"]
    assert s3["saves"] == status["snapshots"]["saves"] == 2
    assert s3["disk_bytes"] == 4 * s3["last_snapshot_bytes"] + 2 * len(b"object")
    assert "private-one" not in json.dumps(status)


def test_service_status_handles_unreadable_directory(tmp_path, persistence_status, monkeypatch):
    path = tmp_path / "sns" / "topics.json"
    path.parent.mkdir()
    path.write_bytes(b"{")
    with pytest.raises(ValueError):
        JsonSnapshot(path).load()

    scandir = os.scandir

    def restricted(directory):
        if directory == path.parent:
            raise PermissionError
        return scandir(directory)

    monkeypatch.setattr(os, "scandir", restricted)
    services = persistence_status()["services"]
    assert services["sns"]["load_errors"] == 1
    assert services["sns"]["disk_bytes"] is None
    assert services["ssm"]["disk_bytes"] == 0


def test_service_last_failure_redacts_data(tmp_path, persistence_status):
    snapshot = JsonSnapshot(tmp_path / "logs" / "state.json")
    snapshot.save({"message": "private-value"})
    snapshot.path.write_bytes(b"private-value")
    snapshot.mirror.write_bytes(b"{")
    with pytest.raises(ValueError):
        snapshot.load()
    status = persistence_status()
    assert status["services"]["logs"]["last_error"] == "load"
    assert status["services"]["logs"]["last_error_at"]
    assert "private-value" not in json.dumps(status)
