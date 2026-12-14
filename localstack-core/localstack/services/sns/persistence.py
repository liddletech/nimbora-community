"""Persist SNS topic configuration without replaying notifications."""

import json
from pathlib import Path

from localstack import config
from localstack.services.plugins import Service
from localstack.services.sns.models import SnsStore, sns_stores
from localstack.state.persistence import (
    RegionalSnapshot,
    persist_mutations,
    service_snapshot,
)

MUTATIONS = {
    "CreateTopic",
    "DeleteTopic",
    "SetTopicAttributes",
    "PutDataProtectionPolicy",
    "Subscribe",
    "Unsubscribe",
    "ConfirmSubscription",
    "SetSubscriptionAttributes",
    "TagResource",
    "UntagResource",
    "AddPermission",
    "RemovePermission",
}


def dump_store(store: SnsStore) -> dict:
    if not store.topics:
        return {}
    subscriptions = {
        arn: store.subscriptions[arn]
        for topic in store.topics.values()
        for arn in topic["subscriptions"]
    }
    return {
        "topics": store.topics,
        "subscriptions": subscriptions,
        "tokens": {
            token: arn for token, arn in store.subscription_tokens.items() if arn in subscriptions
        },
        "tags": {arn: store.tags.get_tags(arn) for arn in store.topics},
    }


def load_store(store: SnsStore, data: dict) -> None:
    store.topics.update(data["topics"])
    store.subscriptions.update(data["subscriptions"])
    store.subscription_tokens.update(data["tokens"])
    for arn, tags in data["tags"].items():
        store.tags.update_tags(arn, tags)
    for arn, subscription in store.subscriptions.items():
        if policy := subscription.get("FilterPolicy"):
            store.subscription_filter_policy[arn] = json.loads(policy)


def enable_persistence(service: Service) -> None:
    snapshot = service_snapshot(Path(config.dirs.data) / "sns" / "topics.json")
    persistence = RegionalSnapshot(snapshot, sns_stores, dump_store, load_store)
    persistence.load()
    persist_mutations(service.skeleton.dispatch_table, MUTATIONS, persistence.save)
