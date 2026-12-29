"""Only local overrides are persisted. The catalog comes from the running build."""

from pathlib import Path

from localstack import config
from localstack.services.servicequotas.provider import (
    CATALOG,
    SERVICE,
    QuotaService,
    QuotaStore,
    valid_value,
)
from localstack.state.persistence import RegionalSnapshot, service_snapshot
from localstack.state.snapshot_io import SnapshotCorrupt


def validate_store(data: dict) -> None:
    if not isinstance(data, dict):
        raise SnapshotCorrupt("Invalid quota override store")
    for service, values in data.items():
        if service not in CATALOG or not isinstance(values, dict) or not values:
            raise SnapshotCorrupt("Invalid service quota overrides")
        for code, value in values.items():
            if not CATALOG[service].get(code, {}).get("Adjustable") or not valid_value(value):
                raise SnapshotCorrupt("Invalid quota override")


def load_store(store: QuotaStore, data: dict) -> None:
    validate_store(data)
    store.overrides = data


def enable_persistence(service: QuotaService) -> None:
    state = RegionalSnapshot(
        service_snapshot(Path(config.dirs.data) / SERVICE / "state.json"),
        service.stores,
        lambda store: store.overrides,
        load_store,
    )
    state.load()
    service.persistence = state
