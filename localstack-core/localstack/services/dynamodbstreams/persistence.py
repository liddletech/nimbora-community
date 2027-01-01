"""Persist stream identities. Kinesis owns the shard graph, records and sequence numbers."""

import re
from pathlib import Path
from threading import RLock

from localstack import config
from localstack.aws.api.dynamodbstreams import StreamStatus, StreamViewType
from localstack.services.dynamodbstreams.models import StreamWrapper, dynamodbstreams_stores
from localstack.state.persistence import JsonSnapshot, service_snapshot
from localstack.state.snapshot_io import SnapshotCorrupt
from localstack.utils.aws import arns

lock = RLock()
_snapshot: JsonSnapshot | None = None


def validate_state(state: dict) -> None:
    try:
        for account, regions in state.items():
            if not re.fullmatch(r"[0-9]{12}", account):
                raise ValueError
            for region, tables in regions.items():
                for table, data in tables.items():
                    label = data["StreamLabel"]
                    StreamViewType(data["StreamViewType"])
                    if (
                        not isinstance(label, str)
                        or not label
                        or not re.fullmatch(r"[\w.-]{3,255}", table)
                    ):
                        raise ValueError
                    if data["StreamArn"] != arns.dynamodb_stream_arn(
                        table_name=table,
                        latest_stream_label=label,
                        account_id=account,
                        region_name=region,
                    ):
                        raise ValueError
                    for source, target in data["mapping"].items():
                        if not re.fullmatch(r"shardId-\d+", source) or not re.fullmatch(
                            r"shardId-\d{20}-" + source[8:], target
                        ):
                            raise ValueError
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        raise SnapshotCorrupt("Invalid DynamoDB Streams metadata") from exc


def enable_persistence() -> None:
    """Either provider can start first. Load their shared store once."""
    global _snapshot
    if (
        not config.KINESIS_PERSISTENCE
        or config.is_env_true("DYNAMODB_IN_MEMORY")
        or config.SNAPSHOT_SAVE_STRATEGY == "MANUAL"
    ):
        return
    with lock:
        if _snapshot is not None:
            return
        snapshot = service_snapshot(Path(config.dirs.data) / "dynamodbstreams" / "state.json")
        state = snapshot.load()
        if state is not None:
            validate_state(state)
            for account, regions in state.items():
                for region, tables in regions.items():
                    store = dynamodbstreams_stores[account][region]
                    for table, data in tables.items():
                        mapping = data.pop("mapping")
                        store.ddb_streams[table] = StreamWrapper(
                            dict(
                                data,
                                TableName=table,
                                StreamStatus=StreamStatus.ENABLING,
                                KeySchema=[],
                                Shards=[],
                            ),
                            mapping,
                        )
        _snapshot = snapshot


def save() -> None:
    with lock:
        if _snapshot is None:
            return
        state = {}
        with dynamodbstreams_stores.lock:
            stores = list(dynamodbstreams_stores.iter_stores())
        for account, region, store in stores:
            if store.ddb_streams:
                state.setdefault(account, {})[region] = {
                    name: {
                        **{
                            key: stream.StreamDescription[key]
                            for key in ("StreamArn", "StreamLabel", "StreamViewType")
                        },
                        "mapping": stream.shards_id_map,
                    }
                    for name, stream in store.ddb_streams.items()
                }
        validate_state(state)
        _snapshot.save(state)
