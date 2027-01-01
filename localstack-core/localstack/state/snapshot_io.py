"""Checksummed JSON snapshots with a redundant copy of the latest commit."""

import base64
import hashlib
import json
import logging
import os
import stat
import tempfile
import time
from collections.abc import Collection
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock

LOG = logging.getLogger(__name__)
_SERVICES = (
    "ssm",
    "dynamodb",
    "s3",
    "secretsmanager",
    "sqs",
    "sns",
    "iam",
    "lambda",
    "logs",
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
    "cloudformation",
)
_stats: dict = {}
_service_stats: dict[str, dict] = {}
_stats_lock = RLock()


def _disk_bytes(directory: Path) -> int | None:
    """Sum regular files without following symlinks or opening resource contents."""
    try:
        if directory.is_symlink():
            return 0
        total = 0
        with os.scandir(directory) as entries:
            for entry in entries:
                try:
                    info = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if stat.S_ISREG(info.st_mode):
                    total += info.st_size
                elif stat.S_ISDIR(info.st_mode):
                    size = _disk_bytes(Path(entry.path))
                    if size is None:
                        return None
                    total += size
        return total
    except FileNotFoundError:
        return 0
    except OSError:
        return None


def snapshot_status(root: Path | None = None, pending: Collection[str] = ()) -> dict:
    """Return process-local counters without exposing paths or customer data."""
    with _stats_lock:
        snapshots = dict(_stats)
        services = {
            name: {
                "saves": 0,
                "loads": 0,
                "recoveries": 0,
                "mirror_repairs": 0,
                "upgrades": 0,
                "save_errors": 0,
                "load_errors": 0,
                "last_save_ms": None,
                "last_snapshot_bytes": None,
                "last_save_at": None,
                "last_error": None,
                "last_error_at": None,
                "last_recovery_at": None,
                "pending": name in pending,
                **_service_stats.get(name, {}),
            }
            for name in _SERVICES
        }
    # Directory scans must not block writers holding the statistics lock.
    for name, metrics in services.items():
        metrics["disk_bytes"] = _disk_bytes(root / name) if root else 0
    return {
        "key_configured": bool(os.environ.get("PERSISTENCE_KEY_FILE")),
        "snapshots": snapshots,
        "services": services,
    }


def _count(service: str, event: str, **measurements) -> None:
    with _stats_lock:
        _stats[event] = _stats.get(event, 0) + 1
        _stats.update(measurements)
        if service in _SERVICES:
            counters = _service_stats.setdefault(service, {})
            counters[event] = counters.get(event, 0) + 1
            counters.update(measurements)
            if event == "saves":
                counters["last_save_at"] = datetime.now(UTC).isoformat()
            elif event in {"load_errors", "save_errors"}:
                counters["last_error"] = event.removesuffix("_errors")
                counters["last_error_at"] = datetime.now(UTC).isoformat()
            elif event == "recoveries":
                counters["last_recovery_at"] = datetime.now(UTC).isoformat()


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


def serialize_state(data: dict) -> bytes:
    return json.dumps(data, separators=(",", ":")).encode()


class JsonSnapshot:
    def __init__(self, path: Path, version: int = 1, *, service: str | None = None):
        self.service = service or path.parent.name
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

    @property
    def requires_encryption(self) -> bool:
        return self.service in {"kms", "acm"}

    @property
    def encrypted(self) -> bool:
        return self._cipher is not None

    def _encode(self, payload: bytes) -> bytes:
        """Wrap a frozen JSON payload once per disk write."""
        if self._cipher:
            nonce = os.urandom(12)
            sealed = nonce + self._cipher.encrypt(nonce, payload, self._aad)
            digest = hashlib.sha256(sealed).hexdigest()
            # Base64 contains no JSON escapes. Avoid serializing the full string again.
            header = f'{{"version":{self.version},"encrypted":"'
            trailer = f'","sha256":"{digest}"}}'
            return b"".join((header.encode(), base64.b64encode(sealed), trailer.encode()))
        if self.requires_encryption:
            raise ValueError(f"{self.service.upper()} snapshots require PERSISTENCE_KEY_FILE")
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
            if self.requires_encryption:
                raise SnapshotCorrupt(f"{self.service.upper()} snapshots must be encrypted")
            state = record.get("state")
            # Alpha snapshots predate checksums.
            if (
                "sha256" in record
                and hashlib.sha256(serialize_state(state)).hexdigest() != record["sha256"]
            ):
                raise SnapshotCorrupt("Snapshot checksum mismatch")
        if not isinstance(state, dict):
            raise SnapshotCorrupt("Invalid snapshot state")
        upgrade = "sha256" not in record or (self._cipher is not None and "encrypted" not in record)
        return state, upgrade

    def verify_copy(self) -> dict:
        """Decode a staged snapshot without repairing, upgrading or counting a service load."""
        state, upgrade = self._decode(self.path.read_bytes())
        if upgrade:
            raise SnapshotCorrupt("Snapshot needs migration before strict verification")
        return state

    def load(self) -> dict | None:
        with self._lock:
            try:
                return self._load()
            except Exception:
                _count(self.service, "load_errors")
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
            _count(self.service, "recoveries")
            LOG.warning("Recovered snapshot from mirror at %s", self.path)
        else:
            # A crash between the two renames leaves the primary authoritative.
            if not upgrade and mirror != primary:
                _replace(self.mirror, primary)
                _sync(self.path.parent)
                _count(self.service, "mirror_repairs")
        if upgrade:
            self._write(serialize_state(state))
            _count(self.service, "upgrades")
        _count(self.service, "loads")
        return state

    def save(self, state: dict) -> None:
        with self._lock:
            self._write(serialize_state(state))

    def _write(self, payload: bytes) -> None:
        start = time.monotonic()
        try:
            content = self._encode(payload)
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            _replace(self.path, content)
            _replace(self.mirror, content)
            _sync(self.path.parent)
        except Exception:
            _count(self.service, "save_errors")
            raise
        _count(
            self.service,
            "saves",
            last_save_ms=round((time.monotonic() - start) * 1000, 2),
            last_snapshot_bytes=len(content),
        )
