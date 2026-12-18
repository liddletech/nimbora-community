"""Schedule verified backups of committed state on a single local volume."""

import json
import logging
import re
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, Thread

from localstack.state.backup import EmptyState, StateChanged, backup
from localstack.state.snapshot_io import SnapshotCorrupt

LOG = logging.getLogger(__name__)


class BackupScheduler:
    def __init__(self, source: Path, interval: int, retention: int):
        if interval <= 0 or retention <= 0:
            raise ValueError("Backup interval and retention must be positive")
        self.source = source
        self.root = source.parent / "backups" / "scheduled"
        self.interval = interval
        self.retention = retention
        self.last_backup: str | None = None
        self.failures = 0
        self.last_error: str | None = None
        self.last_success_at: str | None = None
        self.last_failure_at: str | None = None
        self._stop = Event()
        self._thread = Thread(target=self._run, name="persistence-backups", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join()

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.run_once()
            except Exception:
                LOG.warning(
                    "Automatic backup failed (%s), retrying at the next interval", self.last_error
                )

    def run_once(self) -> Path | None:
        try:
            return self._backup()
        except Exception as exc:
            self.failures += 1
            self.last_failure_at = datetime.now(UTC).isoformat()
            if isinstance(exc, SnapshotCorrupt):
                self.last_error = "snapshot_integrity"
            elif isinstance(exc, sqlite3.DatabaseError):
                self.last_error = "database_integrity"
            elif isinstance(exc, StateChanged):
                self.last_error = "state_changed"
            elif isinstance(exc, OSError):
                self.last_error = "filesystem"
            else:
                self.last_error = "backup_failed"
            raise

    def _backup(self) -> Path | None:
        if not self.source.exists():
            return None
        if self.root.is_symlink() or self.root.parent.is_symlink():
            raise ValueError("Refusing symlink in scheduled backup directory")
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        target = self.root / f"scheduled-{stamp}"
        try:
            backup(self.source, target, scheduled=True)
        except EmptyState:
            return None
        self.last_backup = target.name
        self.last_success_at = datetime.now(UTC).isoformat()
        self.last_error = None
        LOG.info("Created scheduled backup %s", target.name)
        self._prune(target)
        return target

    def _prune(self, latest: Path) -> None:
        previous = []
        for path in self.root.iterdir():
            if path == latest or not re.fullmatch(r"scheduled-\d{8}T\d{12}Z", path.name):
                continue
            manifest = path / "manifest.json"
            if path.is_symlink() or not path.is_dir() or manifest.is_symlink():
                continue
            try:
                data = json.loads(manifest.read_bytes())
            except (ValueError, OSError):
                continue
            if isinstance(data, dict) and data.get("scheduled") == path.name:
                previous.append(path)
        for path in sorted(previous, reverse=True)[self.retention - 1 :]:
            shutil.rmtree(path)


_scheduler: BackupScheduler | None = None


def start_scheduler() -> None:
    from localstack import config
    from localstack.runtime.shutdown import SHUTDOWN_HANDLERS

    global _scheduler
    try:
        scheduler = BackupScheduler(
            Path(config.dirs.data),
            config.PERSISTENCE_BACKUP_INTERVAL,
            config.PERSISTENCE_BACKUP_RETENTION,
        )
    except ValueError as exc:
        LOG.error("Automatic backups disabled: %s", exc)
        return
    scheduler.start()
    SHUTDOWN_HANDLERS.register(scheduler.stop)
    _scheduler = scheduler


def backup_status() -> dict:
    if not _scheduler:
        return {"enabled": False}
    return {
        "enabled": True,
        "interval": _scheduler.interval,
        "retention": _scheduler.retention,
        "last_backup": _scheduler.last_backup,
        "failures": _scheduler.failures,
        "last_error": _scheduler.last_error,
        "last_success_at": _scheduler.last_success_at,
        "last_failure_at": _scheduler.last_failure_at,
    }
