"""Atomic, versioned snapshots for services with JSON-compatible state."""

import logging
from collections.abc import Callable
from pathlib import Path
from threading import RLock, Timer

from localstack import config
from localstack.aws.api import RequestContext
from localstack.aws.api.core import ServiceRequest, ServiceRequestHandler
from localstack.aws.skeleton import DispatchTable
from localstack.services.stores import AccountRegionBundle, BaseStore
from localstack.state.snapshot_io import JsonSnapshot as JsonSnapshot
from localstack.state.snapshot_io import serialize_state

LOG = logging.getLogger(__name__)
_deferred: dict[Path, "DeferredSnapshot"] = {}
_registry_lock = RLock()


class DeferredSnapshot(JsonSnapshot):
    """Keep one immutable pending revision until the next flush."""

    def __init__(self, path: Path, strategy: str, interval: float):
        super().__init__(path)
        if strategy not in {"SCHEDULED", "ON_SHUTDOWN", "MANUAL"}:
            raise ValueError(f"Unknown SNAPSHOT_SAVE_STRATEGY: {strategy}")
        if strategy == "SCHEDULED" and interval <= 0:
            raise ValueError("SNAPSHOT_FLUSH_INTERVAL must be positive")
        self.strategy = strategy
        self.interval = interval
        self._payload: bytes | None = None
        self._timer: Timer | None = None
        self._stopped = False

    @property
    def pending(self) -> bool:
        with self._lock:
            return self._payload is not None

    def save(self, state: dict) -> None:
        with self._lock:
            if self._stopped and self.strategy != "MANUAL":
                super().save(state)
                return
            self._payload = serialize_state(state)
            if self.strategy == "SCHEDULED" and self._timer is None:
                self._schedule()

    def _schedule(self) -> None:
        self._timer = Timer(self.interval, self._tick)
        self._timer.daemon = True
        self._timer.start()

    def _tick(self) -> None:
        with self._lock:
            self._timer = None
            if self._stopped:
                return
            try:
                self.flush()
            except Exception:
                LOG.exception("Failed to flush %s, retrying next interval", self.path)
                self._schedule()

    def flush(self) -> bool:
        with self._lock:
            if self._payload is None:
                return False
            self._write(self._payload)
            self._payload = None
            return True

    def shutdown(self) -> None:
        with self._lock:
            self._stopped = True
            if self._timer:
                self._timer.cancel()
            if self.strategy != "MANUAL":
                try:
                    self.flush()
                except Exception:
                    LOG.exception("Failed to flush %s during shutdown", self.path)


def service_snapshot(path: Path) -> JsonSnapshot:
    from localstack.runtime.shutdown import SHUTDOWN_HANDLERS

    strategy = config.SNAPSHOT_SAVE_STRATEGY or "ON_REQUEST"
    if strategy == "ON_REQUEST":
        return JsonSnapshot(path)
    with _registry_lock:
        if path not in _deferred:
            snapshot = DeferredSnapshot(path, strategy, config.SNAPSHOT_FLUSH_INTERVAL)
            _deferred[path] = snapshot
            SHUTDOWN_HANDLERS.register(snapshot.shutdown)
        return _deferred[path]


def deferred_snapshots() -> list[DeferredSnapshot]:
    with _registry_lock:
        return list(_deferred.values())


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


class RegionalSnapshot[T: BaseStore]:
    """Save and restore the nonempty account and region stores of one service."""

    def __init__(
        self,
        snapshot: JsonSnapshot,
        stores: AccountRegionBundle[T],
        dump_store: Callable[[T], dict],
        load_store: Callable[[T, dict], None],
    ):
        self.snapshot = snapshot
        self.stores = stores
        self.dump_store = dump_store
        self.load_store = load_store
        self.lock = RLock()

    def load(self) -> None:
        state = self.snapshot.load()
        if state is None:
            return
        for account, regions in state.items():
            for region, data in regions.items():
                self.load_store(self.stores[account][region], data)

    def save(self) -> None:
        with self.lock:
            with self.stores.lock:
                stores = list(self.stores.iter_stores())
            state = {}
            for account, region, store in stores:
                if data := self.dump_store(store):
                    state.setdefault(account, {})[region] = data
            self.snapshot.save(state)


def persist_moto_backends(
    table: DispatchTable,
    operations: set[str],
    name: str,
    backends,
    dump: Callable,
    restore: Callable,
    refresh: Callable[[], None] | None = None,
) -> None:
    """Checkpoint a service's Moto backends by account and region or partition."""
    snapshot = service_snapshot(Path(config.dirs.data) / name / "state.json")
    for account, regions in (snapshot.load() or {}).items():
        for region, data in regions.items():
            restore(backends[account][region], data)
    if snapshot.requires_encryption and not snapshot.encrypted:
        LOG.warning("%s is memory-only without PERSISTENCE_KEY_FILE", name.upper())
        return
    if refresh:
        refresh()

    def save() -> None:
        state = {}
        for account, regions in list(backends.items()):
            for region, backend in list(regions.items()):
                if data := dump(backend):
                    state.setdefault(account, {})[region] = data
        snapshot.save(state)
        if refresh:
            refresh()

    persist_mutations(table, operations, save)
