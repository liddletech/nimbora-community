"""Checkpoint Direct PUT definitions without starting listeners or replaying records."""

import re
from datetime import datetime
from pathlib import Path

from botocore.validate import ParamValidator

from localstack import config
from localstack.aws.spec import load_service
from localstack.services.firehose.models import FirehoseStore, firehose_stores
from localstack.services.plugins import Service
from localstack.state.persistence import RegionalSnapshot, persist_mutations, service_snapshot
from localstack.state.snapshot_io import SnapshotCorrupt
from localstack.utils.aws.arns import firehose_stream_arn

S3 = "S3DestinationDescription"
EXTENDED = "ExtendedS3DestinationDescription"
MUTATIONS = {
    "CreateDeliveryStream",
    "UpdateDestination",
    "TagDeliveryStream",
    "UntagDeliveryStream",
    "DeleteDeliveryStream",
}


def dump_store(store: FirehoseStore) -> dict:
    data = {}
    for name, stream in list(store.delivery_streams.items()):
        destinations = stream["Destinations"]
        if (
            stream["DeliveryStreamType"] != "DirectPut"
            or stream.get("Source")
            or len(destinations) != 1
        ):
            continue
        dest = destinations[0]
        if dest.keys() - {"DestinationId", S3, EXTENDED} or bool(dest.get(S3)) == bool(
            dest.get(EXTENDED)
        ):
            continue
        kind = S3 if dest.get(S3) else EXTENDED
        data[name] = {
            "created": stream["CreateTimestamp"].isoformat(),
            "version": stream["VersionId"],
            "id": dest["DestinationId"],
            "kind": kind,
            "destination": dest[kind],
            "tags": store.tags.get_tags(stream["DeliveryStreamARN"]),
        }
    return data


def validate_store(data: dict, account: str, region: str) -> None:
    if not isinstance(data, dict) or not re.fullmatch(r"[0-9]{12}", account) or not region:
        raise SnapshotCorrupt("Invalid Firehose store")
    for name, item in data.items():
        try:
            if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", name) or set(item) != {
                "created",
                "version",
                "id",
                "kind",
                "destination",
                "tags",
            }:
                raise ValueError
            datetime.fromisoformat(item["created"])
            # The provider stores supplied configuration without AWS output defaults.
            dest = item["destination"].copy()
            if "S3BackupDescription" in dest:
                dest["S3BackupConfiguration"] = dest.pop("S3BackupDescription")
            tags = item["tags"]
            kind = item["kind"]
            if (
                kind not in (S3, EXTENDED)
                or not re.fullmatch(r"[0-9]+", item["version"])
                or not isinstance(item["id"], str)
                or not item["id"]
                or not isinstance(tags, dict)
                or not all(isinstance(value, str) for value in tags.values())
                or not re.fullmatch(r"arn:[^:]+:s3:::[^/:]+", dest["BucketARN"])
                or not re.fullmatch(r"arn:[^:]+:iam::[0-9]{12}:role/.+", dest["RoleARN"])
                or ParamValidator()
                .validate(
                    dest,
                    load_service("firehose").shape_for(
                        kind.replace("Description", "Configuration")
                    ),
                )
                .has_errors()
            ):
                raise ValueError
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise SnapshotCorrupt("Invalid Firehose delivery stream") from exc


def load_store(store: FirehoseStore, data: dict) -> None:
    account, region = store._account_id, store._region_name
    validate_store(data, account, region)
    for name, item in data.items():
        arn = firehose_stream_arn(name, account, region)
        dest = {"DestinationId": item["id"], S3: None, EXTENDED: None}
        dest[item["kind"]] = item["destination"]
        store.delivery_streams[name] = {
            "DeliveryStreamName": name,
            "DeliveryStreamARN": arn,
            "DeliveryStreamType": "DirectPut",
            "DeliveryStreamStatus": "ACTIVE",
            "VersionId": item["version"],
            "CreateTimestamp": datetime.fromisoformat(item["created"]),
            "Destinations": [dest],
            "HasMoreDestinations": False,
            "Source": None,
        }
        store.tags.update_tags(arn, item["tags"])


def enable_persistence(service: Service) -> None:
    state = RegionalSnapshot(
        service_snapshot(Path(config.dirs.data) / "firehose" / "state.json"),
        firehose_stores,
        dump_store,
        load_store,
    )
    state.load()
    persist_mutations(service.skeleton.dispatch_table, MUTATIONS, state.save)
