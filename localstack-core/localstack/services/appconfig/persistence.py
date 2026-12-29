"""Check hosted configuration and active deployment references before restore."""

import base64
import re
from pathlib import Path

from localstack import config
from localstack.services.appconfig.provider import MUTATIONS, AppConfigStore, active, stores
from localstack.services.plugins import Service
from localstack.state.persistence import RegionalSnapshot, persist_mutations, service_snapshot
from localstack.state.snapshot_io import SnapshotCorrupt


def _tags(item: dict) -> bool:
    return all(isinstance(k, str) and isinstance(v, str) for k, v in item["tags"].items())


def _validate(data: dict) -> None:
    if set(data) != {"applications", "environments", "profiles"}:
        raise ValueError
    for group, items in data.items():
        names = set()
        for uid, item in items.items():
            app = item.get("ApplicationId")
            name = item["Name"]
            if (
                not re.fullmatch(r"[0-9a-f]{7}", uid)
                or item["Id"] != uid
                or not isinstance(name, str)
                or not name
                or (app, name) in names
                or not _tags(item)
                or (group != "applications" and app not in data["applications"])
            ):
                raise ValueError
            names.add((app, name))
    for uid, profile in data["profiles"].items():
        if (
            profile["LocationUri"] != "hosted"
            or profile["Type"] != "AWS.Freeform"
            or type(profile["latest"]) is not int
            or profile["latest"] < 0
        ):
            raise ValueError
        labels = set()
        for key, version in profile["versions"].items():
            number = version["VersionNumber"]
            if (
                type(number) is not int
                or not 1 <= number <= profile["latest"]
                or str(number) != key
                or version["ApplicationId"] != profile["ApplicationId"]
                or version["ConfigurationProfileId"] != uid
                or not isinstance(version["ContentType"], str)
                or not isinstance(version["Content"], str)
            ):
                raise ValueError
            base64.b64decode(version["Content"], validate=True)
            if "VersionLabel" in version:
                label = version["VersionLabel"]
                if not isinstance(label, str) or label.isdecimal() or label in labels:
                    raise ValueError
                labels.add(label)
    for uid, env in data["environments"].items():
        deployments = env["deployments"]
        profiles = set()
        for key, item in deployments.items():
            profile = item["ConfigurationProfileId"]
            number = item["DeploymentNumber"]
            if (
                type(number) is not int
                or not 1 <= number <= len(deployments)
                or str(number) != key
                or item["EnvironmentId"] != uid
                or item["ApplicationId"] != env["ApplicationId"]
                or data["profiles"][profile]["ApplicationId"] != env["ApplicationId"]
                or item["State"] != "COMPLETE"
                or item["DeploymentStrategyId"] != "AppConfig.AllAtOnce"
                or not 0 <= item["created"] < 253402300800
                or not _tags(item)
            ):
                raise ValueError
            profiles.add(profile)
        # Superseded hosted versions may have been deleted.
        for profile in profiles:
            if (
                active(env, profile)["ConfigurationVersion"]
                not in data["profiles"][profile]["versions"]
            ):
                raise ValueError


def validate_store(data: dict) -> None:
    try:
        _validate(data)
    except (ValueError, KeyError, AttributeError, TypeError) as exc:
        raise SnapshotCorrupt("Invalid AppConfig snapshot") from exc


def load_store(store: AppConfigStore, data: dict) -> None:
    validate_store(data)
    store.data = data
    store.sessions.clear()


def enable_persistence(service: Service) -> None:
    state = RegionalSnapshot(
        service_snapshot(Path(config.dirs.data) / "appconfig" / "state.json"),
        stores,
        lambda store: store.data if store.data["applications"] else {},
        load_store,
    )
    state.load()
    persist_mutations(service.skeleton.dispatch_table, MUTATIONS, state.save)
