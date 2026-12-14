"""Atomic, versioned snapshots for services with JSON-compatible state."""

import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from threading import RLock

from localstack.aws.api import RequestContext
from localstack.aws.api.core import ServiceRequest, ServiceRequestHandler
from localstack.aws.skeleton import DispatchTable


class JsonSnapshot:
    def __init__(self, path: Path, version: int = 1):
        self.path = path
        self.version = version

    def load(self) -> dict | None:
        try:
            content = self.path.read_bytes()
        except FileNotFoundError:
            return None
        snapshot = json.loads(content)
        if snapshot["version"] != self.version or not isinstance(snapshot["state"], dict):
            raise ValueError(f"Invalid or unsupported snapshot at {self.path}")
        return snapshot["state"]

    def save(self, state: dict) -> None:
        directory = self.path.parent
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=directory, delete_on_close=False) as output:
            output.write(json.dumps({"version": self.version, "state": state}).encode())
            output.flush()
            os.fsync(output.fileno())
            output.close()
            os.replace(output.name, self.path)
        fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def persist_mutations(table: DispatchTable, operations: set[str], save: Callable[[], None]) -> None:
    """Serialize mutations with their snapshots, including Moto fallback operations."""
    persist_requests(table, operations, lambda context, request: save())


def persist_requests(
    table: DispatchTable,
    operations: set[str],
    save: Callable[[RequestContext, ServiceRequest], None],
) -> None:
    """Pass the successful mutation to services that checkpoint individual resources."""
    lock = RLock()

    def wrap(handler: ServiceRequestHandler) -> ServiceRequestHandler:
        def persist(context, request):
            with lock:
                result = handler(context, request)
                save(context, request)
                return result

        return persist

    for operation in operations:
        table[operation] = wrap(table[operation])
