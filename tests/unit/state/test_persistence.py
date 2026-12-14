import json
import os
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
    assert list(snapshot.path.parent.iterdir()) == [snapshot.path]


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
