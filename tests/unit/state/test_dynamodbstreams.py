import pytest

from localstack.state.backup import backup
from localstack.state.snapshot_io import JsonSnapshot, SnapshotCorrupt
from localstack.utils.aws import arns


@pytest.fixture
def stream_metadata(state_account_id, state_region_name):
    table = "orders"
    return {
        state_account_id: {
            state_region_name: {
                table: {
                    "StreamLabel": "current",
                    "StreamViewType": "NEW_IMAGE",
                    "StreamArn": arns.dynamodb_stream_arn(
                        table_name=table,
                        latest_stream_label="current",
                        account_id=state_account_id,
                        region_name=state_region_name,
                    ),
                    "mapping": {"shardId-000": "shardId-00000000000000000001-000"},
                }
            }
        }
    }


@pytest.mark.parametrize("field", ["StreamLabel", "StreamArn", "StreamViewType", "mapping"])
def test_invalid_identity(stream_metadata, state_account_id, state_region_name, field):
    from localstack.services.dynamodbstreams.persistence import validate_state

    validate_state(stream_metadata)
    stream_metadata[state_account_id][state_region_name]["orders"][field] = (
        {"shardId-000": "shardId-00000000000000000001-001"} if field == "mapping" else "invalid"
    )
    with pytest.raises(SnapshotCorrupt):
        validate_state(stream_metadata)


def test_missing_stream_dependencies(
    tmp_path, stream_metadata, state_account_id, state_region_name
):
    root = tmp_path / "state"
    JsonSnapshot(root / "dynamodbstreams/state.json").save(stream_metadata)
    with pytest.raises(SnapshotCorrupt, match="DynamoDB table"):
        backup(root, tmp_path / "copy", strict=True)
    JsonSnapshot(root / "dynamodb/metadata.json").save(
        {state_account_id: {"regions": {state_region_name: {"definitions": {"orders": {}}}}}}
    )
    with pytest.raises(SnapshotCorrupt, match="Kinesis"):
        backup(root, tmp_path / "copy", strict=True)


def test_parent_mapping_survives_new_shards(
    tmp_path, monkeypatch, stream_metadata, state_account_id, state_region_name
):
    from localstack import config
    from localstack.services.dynamodbstreams import dynamodbstreams_api, persistence
    from localstack.services.dynamodbstreams.models import DynamoDbStreamsStore
    from localstack.services.stores import AccountRegionBundle

    monkeypatch.setattr(config.dirs, "data", str(tmp_path))
    monkeypatch.setattr(config, "SNAPSHOT_SAVE_STRATEGY", "ON_REQUEST")
    monkeypatch.setattr(config, "KINESIS_PERSISTENCE", True)
    monkeypatch.delenv("DYNAMODB_IN_MEMORY", raising=False)
    snapshot = JsonSnapshot(tmp_path / "dynamodbstreams/state.json")
    snapshot.save(stream_metadata)

    def restore():
        stores = AccountRegionBundle("dynamodbstreams", DynamoDbStreamsStore)
        monkeypatch.setattr(persistence, "dynamodbstreams_stores", stores)
        monkeypatch.setattr(persistence, "_snapshot", None)
        persistence.enable_persistence()
        return stores[state_account_id][state_region_name].ddb_streams["orders"]

    stream = restore()
    parent = dynamodbstreams_api.get_shard_id(stream, "shardId-000")
    child = dynamodbstreams_api.get_shard_id(stream, "shardId-001")
    assert parent == "shardId-00000000000000000001-000"
    assert restore().shards_id_map == {"shardId-000": parent, "shardId-001": child}


@pytest.mark.parametrize(
    "enabled,strategy,view,background",
    [
        (True, "", "NEW_IMAGE", False),
        (True, "ON_REQUEST", "NEW_IMAGE", False),
        (True, "SCHEDULED", "NEW_IMAGE", True),
        (False, "", "NEW_IMAGE", True),
        (True, "", None, True),
    ],
)
def test_stream_write_waits_for_request_checkpoint(
    monkeypatch, state_account_id, state_region_name, enabled, strategy, view, background
):
    from unittest.mock import Mock

    from localstack import config
    from localstack.services.dynamodb.models import TableStreamType
    from localstack.services.dynamodb.provider import DynamoDBProvider

    monkeypatch.setattr(config, "PERSISTENCE", enabled)
    monkeypatch.setattr(config, "KINESIS_PERSISTENCE", True)
    monkeypatch.setattr(config, "SNAPSHOT_SAVE_STRATEGY", strategy)
    provider = Mock()
    records = {
        "orders": {"table_stream_type": TableStreamType(view, is_kinesis=True), "records": []}
    }
    DynamoDBProvider.forward_stream_records(provider, state_account_id, state_region_name, records)
    provider._event_forwarder.forward_to_targets.assert_called_once_with(
        state_account_id, state_region_name, records, background=background
    )
