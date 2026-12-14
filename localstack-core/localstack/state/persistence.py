"""Atomic, versioned snapshots for services with JSON-compatible state."""

from collections.abc import Callable
from threading import RLock

from localstack.aws.api import RequestContext
from localstack.aws.api.core import ServiceRequest, ServiceRequestHandler
from localstack.aws.skeleton import DispatchTable
from localstack.services.stores import AccountRegionBundle, BaseStore
from localstack.state.snapshot_io import JsonSnapshot as JsonSnapshot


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
