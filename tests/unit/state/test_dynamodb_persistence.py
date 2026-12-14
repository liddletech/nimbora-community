from pathlib import Path

from localstack.services.dynamodb.models import DynamoDBStore
from localstack.services.dynamodb.persistence import TableMetadata
from localstack.services.stores import AccountRegionBundle
from localstack.state.persistence import JsonSnapshot


def test_metadata_is_scoped_and_excludes_runtime_state(tmp_path: Path):
    snapshot = JsonSnapshot(tmp_path / "metadata.json")
    stores = AccountRegionBundle("dynamodb", DynamoDBStore, validate=False)
    for account in ("first", "second"):
        for region in ("east", "west"):
            store = stores[account][region]
            store.table_definitions["sample"] = {"TableId": f"{account}-{region}"}
            store.ttl_specifications["sample"] = {"Enabled": True, "AttributeName": region}
            store.TABLE_TAGS[region] = {"owner": account}
            store.backups["excluded"] = object()

    TableMetadata(stores, snapshot).save()
    restored = AccountRegionBundle("dynamodb", DynamoDBStore, validate=False)
    TableMetadata(restored, snapshot).load()
    for account, region, original in stores.iter_stores():
        store = restored[account][region]
        assert store.table_definitions == original.table_definitions
        assert store.ttl_specifications == original.ttl_specifications
        assert store.TABLE_TAGS == original.TABLE_TAGS
        assert not store.backups

    restored.reset()
    TableMetadata(restored, snapshot).save()
    assert snapshot.load() == {}
