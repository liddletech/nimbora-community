"""Regional snapshots for Cloud Map HTTP discovery."""

import math
import re
from pathlib import Path

from localstack import config
from localstack.services.plugins import Service
from localstack.services.servicediscovery.provider import HEALTH, MUTATIONS, DiscoveryStore, stores
from localstack.state.persistence import RegionalSnapshot, persist_mutations, service_snapshot
from localstack.state.snapshot_io import SnapshotCorrupt


def _strings(value: dict) -> bool:
    return isinstance(value, dict) and all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    )


def _timestamp(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value < 253402300800


def _validate(data: dict) -> None:
    if set(data) != {"namespaces", "services", "operations"}:
        raise ValueError
    names = set()
    for kind, prefix in (("namespaces", "ns-"), ("services", "srv-")):
        for uid, item in data[kind].items():
            name = item["name"]
            parent = item["namespace"] if kind == "services" else None
            if (
                not re.fullmatch(prefix + r"[0-9a-f]{16}", uid)
                or not isinstance(name, str)
                or not name
                or (parent, name) in names
                or not _timestamp(item["created"])
                or not _strings(item["tags"])
                or any(
                    item[key] is not None and not isinstance(item[key], str)
                    for key in ("description", "token")
                )
            ):
                raise ValueError
            names.add((parent, name))
            if kind == "namespaces":
                if not isinstance(item["operation"], str):
                    raise ValueError
                continue
            if (
                parent not in data["namespaces"]
                or type(item["revision"]) is not int
                or item["revision"] < len(item["instances"])
                or (item["custom"] is not None and not isinstance(item["custom"], dict))
            ):
                raise ValueError
            for key, instance in item["instances"].items():
                if (
                    not key
                    or instance["health"] not in HEALTH
                    or not _strings(instance["attributes"])
                    or not isinstance(instance["operation"], str)
                    or (instance["token"] is not None and not isinstance(instance["token"], str))
                ):
                    raise ValueError
    for uid, op in data["operations"].items():
        if (
            not re.fullmatch(r"[0-9a-f]{16}", uid)
            or not _timestamp(op["created"])
            or not _strings(op["Targets"])
            or op["Type"]
            not in {
                "CREATE_NAMESPACE",
                "UPDATE_NAMESPACE",
                "DELETE_NAMESPACE",
                "UPDATE_SERVICE",
                "REGISTER_INSTANCE",
                "DEREGISTER_INSTANCE",
            }
        ):
            raise ValueError


def validate_store(data: dict, account: str, region: str) -> None:
    try:
        _validate(data)
    except (TypeError, KeyError, ValueError, AttributeError, OverflowError) as exc:
        raise SnapshotCorrupt(f"Invalid Cloud Map snapshot for {account}/{region}") from exc


def load_store(store: DiscoveryStore, data: dict) -> None:
    validate_store(data, store._account_id, store._region_name)
    store.data = data


def enable_persistence(service: Service) -> None:
    state = RegionalSnapshot(
        service_snapshot(Path(config.dirs.data) / "servicediscovery" / "state.json"),
        stores,
        lambda store: store.data if any(store.data.values()) else {},
        load_store,
    )
    state.load()
    persist_mutations(service.skeleton.dispatch_table, MUTATIONS, state.save)
