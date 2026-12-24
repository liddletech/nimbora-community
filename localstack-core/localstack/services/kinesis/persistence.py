"""Checkpoint native Kinesis streams without replaying records or issuing new sequence numbers."""

import base64
import json
import math
import re
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from localstack import config
from localstack.services.plugins import Service
from localstack.state.persistence import persist_requests, service_snapshot
from localstack.state.snapshot_io import SnapshotCorrupt

MUTATIONS = {
    "CreateStream",
    "DeleteStream",
    "PutRecord",
    "PutRecords",
    "SplitShard",
    "MergeShards",
    "UpdateShardCount",
    "UpdateStreamMode",
    "AddTagsToStream",
    "RemoveTagsFromStream",
    "IncreaseStreamRetentionPeriod",
    "DecreaseStreamRetentionPeriod",
    "EnableEnhancedMonitoring",
    "DisableEnhancedMonitoring",
    "StartStreamEncryption",
    "StopStreamEncryption",
    "RegisterStreamConsumer",
    "DeregisterStreamConsumer",
}


def _validate_stream(stream: dict, now: float | None) -> None:
    retention = stream["retentionPeriod"]
    hours = retention["length"]
    if (
        retention["unit"] != "HOURS"
        or not 24 <= hours <= 8760
        or not isinstance(stream["tags"], dict)
    ):
        raise SnapshotCorrupt("Invalid Kinesis retention or tags")
    ranges = []
    parents = {}
    for key, records in stream["shards"].items():
        shard = json.loads(key)
        uid = shard["ShardId"]
        if uid in parents or not isinstance(records, list):
            raise SnapshotCorrupt("Invalid Kinesis shard")
        parents[uid] = [
            p for p in (shard.get("AdjacentParentShardId"), shard.get("ParentShardId")) if p
        ]
        bounds = shard["HashKeyRange"]
        start, end = int(bounds["StartingHashKey"]), int(bounds["EndingHashKey"])
        if not 0 <= start <= end < 2**128:
            raise SnapshotCorrupt("Invalid Kinesis hash range")
        if shard["SequenceNumberRange"]["EndingSequenceNumber"] is None:
            ranges.append((start, end))
        previous = -1
        for record in records:
            sequence = int(record["SequenceNumber"])
            if (
                sequence <= previous
                or not record["PartitionKey"]
                or not math.isfinite(record["ApproximateArrivalTimestamp"])
            ):
                raise SnapshotCorrupt("Invalid Kinesis record")
            base64.b64decode(record["Data"], validate=True)
            previous = sequence
        if now is not None:
            records[:] = [
                r for r in records if r["ApproximateArrivalTimestamp"] >= now - hours * 3600
            ]
    if any(
        parent not in parents or parent == uid for uid, refs in parents.items() for parent in refs
    ):
        raise SnapshotCorrupt("Missing Kinesis parent shard")
    cursor = 0
    for start, end in sorted(ranges):
        if start != cursor:
            raise SnapshotCorrupt("Overlapping or missing Kinesis hash range")
        cursor = end + 1
    if cursor != 2**128:
        raise SnapshotCorrupt("Incomplete Kinesis hash space")


def validate_state(state: dict, now: float | None = None) -> None:
    """Verify account ownership and topology. Trim expired records only on live load/save."""
    try:
        for account, data in state.items():
            if not re.fullmatch(r"[0-9]{12}", account):
                raise SnapshotCorrupt("Invalid Kinesis account")
            for arn, stream in data["streams"].items():
                parts = arn.split(":", 5)
                if (
                    len(parts) != 6
                    or parts[0] != "arn"
                    or parts[2] != "kinesis"
                    or not parts[3]
                    or parts[4] != account
                    or parts[5] != "stream/" + stream["streamName"]
                    or stream["streamArn"] != arn
                    or stream["streamStatus"] != "ACTIVE"
                ):
                    raise SnapshotCorrupt("Invalid Kinesis stream identity or status")
                _validate_stream(stream, now)
    except SnapshotCorrupt:
        raise
    except (ValueError, TypeError, AttributeError, KeyError, OverflowError) as exc:
        raise SnapshotCorrupt("Invalid Kinesis snapshot") from exc


def _checkpoint(path: Path) -> dict:
    # The mock writes periodically, independently of HTTP responses. Skip a write
    # that may already have been in flight when the request completed.
    deadline = time.monotonic() + 15 + float(config.KINESIS_LATENCY) / 1000
    previous = path.stat().st_mtime_ns if path.exists() else None
    writes = 0
    while time.monotonic() < deadline:
        time.sleep(0.01)
        try:
            modified = path.stat().st_mtime_ns
            if modified == previous:
                continue
            previous = modified
            writes += 1
            if writes < 2:
                continue
            data = json.loads(path.read_bytes())
            if all(s["streamStatus"] == "ACTIVE" for s in data["streams"].values()):
                return data
        except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError):
            continue
    raise TimeoutError("Kinesis did not finish writing a stable checkpoint")


def enable_persistence(service: Service, manager) -> None:
    folder = Path(config.dirs.data) / "kinesis"
    snapshot = service_snapshot(folder / "state.json")
    state = snapshot.load()
    if state is None:
        # Previous versions used the mock's raw account files.
        state = {
            p.stem: json.loads(p.read_bytes())
            for p in folder.glob("*.json")
            if re.fullmatch(r"[0-9]{12}", p.stem)
        }
    validate_state(state, now=time.time())
    # Native JSON is plaintext. Keep it in a private, disposable directory
    # outside the volume, including when snapshot encryption is configured.
    manager.workspace = TemporaryDirectory(prefix="kinesis-", dir="/tmp")
    root = Path(manager.workspace.name)
    for account, data in state.items():
        (root / f"{account}.json").write_text(json.dumps(data))

    def save(context, request):
        account = context.account_id
        data = _checkpoint(root / f"{account}.json")
        validate_state({account: data}, now=time.time())
        state[account] = data
        snapshot.save(state)

    persist_requests(service.skeleton.dispatch_table, MUTATIONS, save)
