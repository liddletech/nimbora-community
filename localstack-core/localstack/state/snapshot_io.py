"""Checksummed JSON snapshots with a redundant copy of the latest commit."""

import base64
import hashlib
import json
import logging
import os
import tempfile
import time
from collections import Counter
from pathlib import Path
from threading import RLock

LOG = logging.getLogger(__name__)
_stats = Counter()
_stats_lock = RLock()


def snapshot_status() -> dict:
    """Return process-local counters without exposing paths or customer data."""
    with _stats_lock:
        return {
            "key_configured": bool(os.environ.get("PERSISTENCE_KEY_FILE")),
            "snapshots": dict(_stats),
        }


def _count(event: str) -> None:
    with _stats_lock:
        _stats[event] += 1


class SnapshotCorrupt(ValueError):
    """Only integrity or syntax failures allow fallback to a mirror."""


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _replace(path: Path, content: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete_on_close=False) as output:
        output.write(content)
        output.flush()
        os.fsync(output.fileno())
        output.close()
        os.replace(output.name, path)


def _sync(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _json(data: dict) -> bytes:
    return json.dumps(data, separators=(",", ":")).encode()


class JsonSnapshot:
    def __init__(self, path: Path, version: int = 1):
        self.path = path
        self.mirror = path.with_name(path.name + ".mirror")
        self.version = version
        self._lock = RLock()
        self._cipher = None
        if key_file := os.environ.get("PERSISTENCE_KEY_FILE"):
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM

            key = Path(key_file).read_bytes()
            if len(key) != 32:
                raise ValueError("PERSISTENCE_KEY_FILE must contain exactly 32 raw bytes")
            self._cipher = AESGCM(key)
        self._aad = f"{version}/{path.parent.name}/{path.name}".encode()

    def _encode(self, state: dict) -> bytes:
        payload = _json(state)
        if self._cipher:
            nonce = os.urandom(12)
            sealed = nonce + self._cipher.encrypt(nonce, payload, self._aad)
            return _json(
                {
                    "version": self.version,
                    "encrypted": base64.b64encode(sealed).decode("ascii"),
                    "sha256": hashlib.sha256(sealed).hexdigest(),
                }
            )
        digest = hashlib.sha256(payload).hexdigest()
        header = f'{{"version":{self.version},"sha256":"{digest}","state":'
        return b"".join((header.encode(), payload, b"}"))

    def _decode(self, content: bytes) -> tuple[dict, bool]:
        try:
            record = json.loads(content)
        except ValueError as exc:
            raise SnapshotCorrupt("Unreadable snapshot JSON") from exc
        if not isinstance(record, dict) or "version" not in record:
            raise SnapshotCorrupt("Missing snapshot envelope")
        if record["version"] != self.version:
            raise ValueError(f"unsupported snapshot version at {self.path}")
        if "encrypted" in record:
            if not self._cipher:
                raise ValueError("Encrypted snapshot requires PERSISTENCE_KEY_FILE")
            try:
                sealed = base64.b64decode(record["encrypted"], validate=True)
            except (ValueError, TypeError) as exc:
                raise SnapshotCorrupt("Invalid encrypted payload") from exc
            if hashlib.sha256(sealed).hexdigest() != record.get("sha256"):
                raise SnapshotCorrupt("Encrypted snapshot checksum mismatch")
            # Authentication failure can mean a wrong key. Never rewrite either copy.
            state = json.loads(self._cipher.decrypt(sealed[:12], sealed[12:], self._aad))
        else:
            state = record.get("state")
            # Alpha snapshots predate checksums.
            if "sha256" in record and hashlib.sha256(_json(state)).hexdigest() != record["sha256"]:
                raise SnapshotCorrupt("Snapshot checksum mismatch")
        if not isinstance(state, dict):
            raise SnapshotCorrupt("Invalid snapshot state")
        upgrade = "sha256" not in record or (self._cipher is not None and "encrypted" not in record)
        return state, upgrade

    def load(self) -> dict | None:
        with self._lock:
            try:
                return self._load()
            except Exception:
                _count("load_errors")
                raise

    def _load(self) -> dict | None:
        primary = _read(self.path)
        mirror = _read(self.mirror)
        if primary is None and mirror is None:
            return None
        try:
            if primary is None:
                raise SnapshotCorrupt("Missing primary snapshot")
            state, upgrade = self._decode(primary)
        except SnapshotCorrupt:
            if mirror is None:
                raise
            state, upgrade = self._decode(mirror)
            if not upgrade:
                _replace(self.path, mirror)
                _sync(self.path.parent)
            _count("recoveries")
            LOG.warning("Recovered snapshot from mirror at %s", self.path)
        else:
            # A crash between the two renames leaves the primary authoritative.
            if not upgrade and mirror != primary:
                _replace(self.mirror, primary)
                _sync(self.path.parent)
                _count("mirror_repairs")
        if upgrade:
            self.save(state)
            _count("upgrades")
        _count("loads")
        return state

    def save(self, state: dict) -> None:
        with self._lock:
            start = time.monotonic()
            try:
                content = self._encode(state)
                self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                _replace(self.path, content)
                _replace(self.mirror, content)
                _sync(self.path.parent)
            except Exception:
                _count("save_errors")
                raise
            with _stats_lock:
                _stats["saves"] += 1
                _stats["last_save_ms"] = round((time.monotonic() - start) * 1000, 2)
                _stats["last_snapshot_bytes"] = len(content)
