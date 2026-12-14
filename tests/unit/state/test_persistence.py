import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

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
