import json

import pytest

from localstack.state.snapshot_io import SnapshotCorrupt
from localstack.utils.aws.arns import kinesis_stream_arn


@pytest.fixture
def stream_state(state_account_id, state_region_name):
    arn = kinesis_stream_arn("events", state_account_id, state_region_name)
    shard = {
        "ShardId": "shardId-000000000000",
        "ParentShardId": None,
        "AdjacentParentShardId": None,
        "HashKeyRange": {"StartingHashKey": "0", "EndingHashKey": str(2**128 - 1)},
        "SequenceNumberRange": {"StartingSequenceNumber": "1", "EndingSequenceNumber": None},
    }
    records = [
        {
            "Data": "AAE=",
            "SequenceNumber": str(i),
            "PartitionKey": "key",
            "ApproximateArrivalTimestamp": i * 3600,
        }
        for i in (1, 25)
    ]
    stream = {
        "streamName": "events",
        "streamArn": arn,
        "streamStatus": "ACTIVE",
        "tags": {},
        "retentionPeriod": {"length": 24, "unit": "HOURS"},
        "shards": {json.dumps(shard): records},
    }
    return {state_account_id: {"streams": {arn: stream}}}, stream, records


def test_retention_and_sequence_numbers(stream_state):
    from localstack.services.kinesis.persistence import validate_state

    state, stream, records = stream_state
    validate_state(state, now=26 * 3600)
    assert [r["SequenceNumber"] for r in records] == ["25"]
    assert stream["streamStatus"] == "ACTIVE"


@pytest.mark.parametrize("broken", ["identity", "order", "partition", "parent", "range", "data"])
def test_invalid_stream_rejected(stream_state, broken, tmp_path):
    from localstack.state.backup import backup, verify
    from localstack.state.snapshot_io import JsonSnapshot

    state, stream, records = stream_state
    if broken == "identity":
        stream["streamArn"] = "other"
    elif broken == "order":
        records.reverse()
    elif broken == "partition":
        records[0]["PartitionKey"] = ""
    elif broken == "data":
        records[0]["Data"] = "??"
    else:
        shard = json.loads(next(iter(stream["shards"])))
        if broken == "parent":
            shard["ParentShardId"] = "missing"
        else:
            shard["HashKeyRange"]["StartingHashKey"] = "10"
        stream["shards"] = {json.dumps(shard): records}
    root = tmp_path / "state"
    JsonSnapshot(root / "kinesis/state.json").save(state)
    backup(root, tmp_path / "copy")
    with pytest.raises(SnapshotCorrupt):
        verify(tmp_path / "copy", strict=True)


def test_disabled_kinesis(monkeypatch):
    from localstack import config
    from localstack.services import providers
    from localstack.services.kinesis import persistence

    monkeypatch.setattr(config, "PERSISTENCE", False)
    monkeypatch.setattr(
        persistence, "enable_persistence", lambda *_: pytest.fail("unexpected snapshot")
    )
    service = providers.kinesis.factory().create_service()
    assert persistence.MUTATIONS <= service.skeleton.dispatch_table.keys()


def test_native_migration_and_snapshot_precedence(stream_state, tmp_path, monkeypatch):
    from pathlib import Path
    from unittest.mock import Mock

    from localstack import config
    from localstack.services.kinesis import persistence
    from localstack.state.snapshot_io import JsonSnapshot

    state, _, _ = stream_state
    account = next(iter(state))
    monkeypatch.setattr(config.dirs, "data", str(tmp_path))
    folder = tmp_path / "kinesis"
    folder.mkdir()
    legacy = folder / f"{account}.json"
    legacy.write_text(json.dumps(state[account]))
    manager = Mock()
    service = Mock()
    service.skeleton.dispatch_table = {op: Mock() for op in persistence.MUTATIONS}
    persistence.enable_persistence(service, manager)
    with manager.workspace as workspace:
        native = json.loads((Path(workspace) / legacy.name).read_bytes())
        assert native["streams"].keys() == state[account]["streams"].keys()
    JsonSnapshot(folder / "state.json").save({account: {"streams": {}}})
    persistence.enable_persistence(service, manager)
    with manager.workspace as workspace:
        assert json.loads((Path(workspace) / legacy.name).read_bytes()) == {"streams": {}}
