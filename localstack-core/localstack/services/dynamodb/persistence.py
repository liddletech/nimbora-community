"""Persist LocalStack metadata alongside the databases owned by DynamoDB Local."""

from pathlib import Path

from localstack import config
from localstack.services.dynamodb.models import DynamoDBStore, dynamodb_stores
from localstack.services.plugins import Service
from localstack.services.stores import AccountRegionBundle
from localstack.state.persistence import JsonSnapshot, persist_mutations

MUTATIONS = {
    "CreateTable",
    "UpdateTable",
    "DeleteTable",
    "UpdateTimeToLive",
    "TagResource",
    "UntagResource",
}


class TableMetadata:
    def __init__(self, stores: AccountRegionBundle[DynamoDBStore], snapshot: JsonSnapshot):
        self.stores = stores
        self.snapshot = snapshot

    def load(self) -> None:
        state = self.snapshot.load()
        if state is None:
            return
        for account, data in state.items():
            for region, metadata in data["regions"].items():
                store = self.stores[account][region]
                store.table_definitions.update(metadata["definitions"])
                store.ttl_specifications.update(metadata["ttl"])
                store.TABLE_TAGS.update(data["tags"])

    def save(self) -> None:
        state = {}
        # Reads can initialize new region stores while a metadata request is running.
        with self.stores.lock:
            stores = list(self.stores.iter_stores())
        for account, region, store in stores:
            if not (store.table_definitions or store.ttl_specifications or store.TABLE_TAGS):
                continue
            # Tags are shared across regions and keyed by the regional table ARN.
            data = state.setdefault(account, {"tags": store.TABLE_TAGS, "regions": {}})
            data["regions"][region] = {
                "definitions": store.table_definitions,
                "ttl": store.ttl_specifications,
            }
        self.snapshot.save(state)


def enable_persistence(service: Service) -> None:
    snapshot = JsonSnapshot(Path(config.dirs.data) / "dynamodb" / "metadata.json")
    metadata = TableMetadata(dynamodb_stores, snapshot)
    metadata.load()
    persist_mutations(service.skeleton.dispatch_table, MUTATIONS, metadata.save)
