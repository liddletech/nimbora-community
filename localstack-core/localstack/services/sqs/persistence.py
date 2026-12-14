"""Persist SQS message state and rebuild runtime queues and locks on load."""

import base64
import time
from pathlib import Path

from localstack import config
from localstack.services.plugins import Service
from localstack.services.sqs.constants import DEDUPLICATION_INTERVAL_IN_SEC
from localstack.services.sqs.models import (
    FifoQueue,
    SqsMessage,
    SqsQueue,
    SqsStore,
    StandardQueue,
    sqs_stores,
)
from localstack.services.sqs.provider import SqsProvider, extract_wait_time_seconds_from_headers
from localstack.state.persistence import (
    RegionalSnapshot,
    persist_mutations,
    service_snapshot,
)

MUTATIONS = {
    "CreateQueue",
    "DeleteQueue",
    "PurgeQueue",
    "SetQueueAttributes",
    "TagQueue",
    "UntagQueue",
    "AddPermission",
    "RemovePermission",
    "SendMessage",
    "SendMessageBatch",
    "DeleteMessage",
    "DeleteMessageBatch",
    "ChangeMessageVisibility",
    "ChangeMessageVisibilityBatch",
}

MESSAGE_FIELDS = (
    "created",
    "delay_seconds",
    "receive_count",
    "first_received",
    "last_received",
    "visibility_timeout",
    "visibility_deadline",
    "sequence_number",
)


def dump_message(item: SqsMessage) -> dict:
    message = item.message.copy()
    message["Attributes"] = message["Attributes"].copy()
    if attributes := message.get("MessageAttributes"):
        message["MessageAttributes"] = {
            name: {
                key: base64.b64encode(value).decode("ascii") if key == "BinaryValue" else value
                for key, value in attribute.items()
            }
            for name, attribute in attributes.items()
        }
    return {
        "message": message,
        "priority": item.priority,
        "handles": sorted(item.receipt_handles),
        **{field: getattr(item, field) for field in MESSAGE_FIELDS},
    }


def load_message(record: dict) -> SqsMessage:
    message = record["message"]
    for attribute in (message.get("MessageAttributes") or {}).values():
        if "BinaryValue" in attribute:
            attribute["BinaryValue"] = base64.b64decode(attribute["BinaryValue"], validate=True)
    item = SqsMessage(record["priority"], message)
    for field in MESSAGE_FIELDS:
        setattr(item, field, record[field])
    item.receipt_handles.update(record["handles"])
    return item


def dump_queue(queue: SqsQueue) -> dict:
    with queue.mutex:
        data = {
            "attributes": queue.attributes.copy(),
            "purge_timestamp": queue.purge_timestamp,
            "delayed": [dump_message(item) for item in queue.delayed],
            "inflight": [dump_message(item) for item in list(queue.inflight)],
        }
        if isinstance(queue, FifoQueue):
            with queue.message_group_queue.mutex:
                data["ready"] = [
                    group.message_group_id for group in queue.message_group_queue.queue
                ]
            data["visible"] = [
                dump_message(item)
                for group in queue.message_groups.values()
                for item in group.messages
            ]
            data["deduplication_scope"] = queue.deduplication_scope
            # Deduplication outlives deletion. Only the ID, group and timestamp are needed.
            cutoff = time.time() - DEDUPLICATION_INTERVAL_IN_SEC
            data["deduplication"] = {
                key: [item.message_id, item.message_group_id, item.priority]
                for key, item in queue.deduplication.items()
                if item.priority > cutoff
            }
        else:
            with queue.visible.mutex:
                data["visible"] = [
                    dump_message(item) for item in queue.visible.queue if not item.deleted
                ]
        return data


def load_queue(name: str, region: str, account: str, data: dict) -> SqsQueue:
    cls = FifoQueue if name.endswith(".fifo") else StandardQueue
    queue = cls(name, region, account)
    queue.attributes = data["attributes"]
    queue.purge_timestamp = data["purge_timestamp"]
    for status in ("inflight", "delayed", "visible"):
        for record in data[status]:
            item = load_message(record)
            queue.receipts.update(dict.fromkeys(item.receipt_handles, item))
            if status == "inflight":
                queue.add_inflight_message(item)
                if isinstance(queue, FifoQueue):
                    queue.inflight_groups.add(queue.get_message_group(item.message_group_id))
            elif status == "delayed":
                queue.delayed.add(item)
            elif isinstance(queue, FifoQueue):
                queue.get_message_group(item.message_group_id).push(item)
            else:
                queue.visible.put_nowait(item)

    if isinstance(queue, FifoQueue):
        queue.deduplication_scope = data["deduplication_scope"]
        for key, (message_id, group_id, priority) in data["deduplication"].items():
            queue.deduplication[key] = SqsMessage(
                priority, {"MessageId": message_id}, message_group_id=group_id
            )
        for group_id in data["ready"]:
            queue.message_group_queue.put_nowait(queue.get_message_group(group_id))

    queue.requeue_inflight_messages()
    queue.enqueue_delayed_messages()
    if config.SQS_ENABLE_MESSAGE_RETENTION_PERIOD:
        queue.remove_expired_messages()
    return queue


def dump_store(store: SqsStore) -> dict:
    if not store.queues and not store.deleted:
        return {}
    return {
        "queues": {name: dump_queue(queue) for name, queue in list(store.queues.items())},
        "tags": store.tags.get_resource_tag_map(),
        "deleted": store.deleted.copy(),
    }


def load_store(store: SqsStore, data: dict) -> None:
    for name, record in data["queues"].items():
        queue = load_queue(name, store._region_name, store._account_id, record)
        store.queues[name] = queue
        if tags := data["tags"].get(queue.arn):
            store.tags.update_tags(queue.arn, tags)
    store.deleted.update(data["deleted"])
    store.expire_deleted()


def enable_persistence(service: Service, provider: SqsProvider) -> None:
    snapshot = service_snapshot(Path(config.dirs.data) / "sqs" / "queues.json")
    persistence = RegionalSnapshot(snapshot, sqs_stores, dump_store, load_store)
    persistence.load()
    table = service.skeleton.dispatch_table
    poll_empty = table["ReceiveMessage"]
    persist_mutations(table, MUTATIONS | {"ReceiveMessage"}, persistence.save)
    receive = table["ReceiveMessage"]

    def receive_and_save(context, request):
        # Wait outside the mutation lock so producers can send. The actual dequeue,
        # receipt creation and any DLQ transfer share one snapshot with the result.
        queue = provider._resolve_queue(context, queue_url=request.get("QueueUrl"))
        wait = request.get("WaitTimeSeconds", queue.wait_time_seconds)
        if extract_wait_time_seconds_from_headers(context):
            result = poll_empty(context, request)
            persistence.save()
            return result
        if not wait or not 0 < wait <= 20:
            return receive(context, request)

        ready = queue.message_group_queue if isinstance(queue, FifoQueue) else queue.visible
        deadline = time.monotonic() + wait
        while True:
            with ready.not_empty:
                ready.not_empty.wait_for(
                    lambda: ready.queue or ready.is_shutdown, timeout=deadline - time.monotonic()
                )
            result = receive(context, {**request, "WaitTimeSeconds": 0})
            if result.get("Messages") or ready.is_shutdown or time.monotonic() >= deadline:
                return result

    table["ReceiveMessage"] = receive_and_save
    provider._message_move_task_manager.on_message_moved = persistence.save
