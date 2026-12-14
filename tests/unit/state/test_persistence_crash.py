"""Kill disposable writers at specific filesystem boundaries and reopen their data."""

import multiprocessing
import os
import signal
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import pytest

from localstack.state.backup import restore, verify
from localstack.state.persistence import DeferredSnapshot
from localstack.state.scheduled import BackupScheduler
from localstack.state.snapshot_io import JsonSnapshot


def kill_writer() -> None:
    os.kill(os.getpid(), signal.SIGKILL)


def run_until_killed(writer: Callable, *args) -> None:
    process = multiprocessing.get_context("spawn").Process(target=writer, args=args)
    try:
        process.start()
        process.join(timeout=30)
        if process.is_alive():
            process.kill()
            process.join()
            pytest.fail("Writer did not reach the requested crash point")
        assert process.exitcode == -signal.SIGKILL
    finally:
        process.close()


def replace_snapshot(path: Path, before_mirror: bool) -> None:
    snapshot = JsonSnapshot(path)
    replace = os.replace

    def interrupt(source, destination):
        if destination == (snapshot.mirror if before_mirror else snapshot.path):
            kill_writer()
        replace(source, destination)

    with patch("os.replace", interrupt):
        snapshot.save({"deleted": True})


@pytest.mark.parametrize("before_mirror", [False, True])
@pytest.mark.parametrize("encrypted", [False, True])
def test_kill_during_replacement(tmp_path, monkeypatch, before_mirror, encrypted):
    if encrypted:
        key = tmp_path / "key"
        key.write_bytes(os.urandom(32))
        monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(key))
    path = tmp_path / "state.json"
    JsonSnapshot(path).save({"deleted": False})
    run_until_killed(replace_snapshot, path, before_mirror)

    reopened = JsonSnapshot(path)
    assert reopened.load() == {"deleted": before_mirror}
    assert reopened.path.read_bytes() == reopened.mirror.read_bytes()
    reopened.save({"revision": 3})
    assert JsonSnapshot(path).load() == {"revision": 3}


def defer_snapshot(path: Path, strategy: str) -> None:
    snapshot = DeferredSnapshot(path, strategy, 3600)
    snapshot.save({"revision": 2})
    snapshot.flush()
    snapshot.save({"revision": 3})
    kill_writer()


@pytest.mark.parametrize("strategy", ["MANUAL", "SCHEDULED", "ON_SHUTDOWN"])
def test_kill_preserves_only_last_flush(tmp_path, strategy):
    path = tmp_path / "state.json"
    JsonSnapshot(path).save({"revision": 1})
    run_until_killed(defer_snapshot, path, strategy)
    assert JsonSnapshot(path).load() == {"revision": 2}


def interrupt_copy(source: Path) -> None:
    import shutil

    copy = shutil.copyfile

    def interrupt(src, dst, **kwargs):
        copy(src, dst, **kwargs)
        kill_writer()

    with patch("shutil.copyfile", interrupt):
        BackupScheduler(source, interval=60, retention=1).run_once()


def test_kill_during_backup_keeps_last_verified_copy(tmp_path):
    source = tmp_path / "state"
    source.mkdir()
    (source / "one").write_bytes(b"first")
    (source / "two").write_bytes(b"second")
    scheduler = BackupScheduler(source, interval=60, retention=1)
    first = scheduler.run_once()
    (source / "one").write_bytes(b"changed")
    run_until_killed(interrupt_copy, source)
    assert list(scheduler.root.glob("scheduled-*")) == [first]
    restore(first, tmp_path / "restored")
    assert (tmp_path / "restored/one").read_bytes() == b"first"
    verify(scheduler.run_once())
    assert not first.exists()
