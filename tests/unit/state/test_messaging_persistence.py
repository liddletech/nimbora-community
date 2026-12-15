import json
import time

import pytest

from localstack.services.sns import persistence as sns
from localstack.services.sns.models import SnsStore
from localstack.services.sqs import persistence as sqs
from localstack.services.sqs.models import FifoQueue, SqsStore, StandardQueue
from localstack.services.stores import AccountRegionBundle
from localstack.state.persistence import JsonSnapshot, RegionalSnapshot
from localstack.utils.strings import long_uid


@pytest.fixture
def message():
    def create(body):
        return {"MessageId": long_uid(), "Body": body}

    return create


def restart(queue, state_account_id, state_region_name):
    record = json.loads(json.dumps(sqs.dump_queue(queue)))
    return sqs.load_queue(queue.name, state_region_name, state_account_id, record)


def test_fifo_inflight_group_and_deduplication(state_account_id, state_region_name, message):
    queue = FifoQueue("orders.fifo", state_region_name, state_account_id, {"FifoQueue": "true"})
    first = queue.put(message("first"), message_group_id="a", message_deduplication_id="1")
    queue.put(message("second"), message_group_id="a", message_deduplication_id="2")
    receipt = queue.receive(visibility_timeout=120).receipt_handles[0]
    restored = restart(queue, state_account_id, state_region_name)
    assert not restored.receive().successful
    restored.remove(receipt)
    duplicate = restored.put(message("retry"), message_group_id="a", message_deduplication_id="1")
    assert duplicate.message_id == first.message_id
    assert [item.message["Body"] for item in restored.receive(10).successful] == ["second"]


def test_standard_deadlines_and_binary_attributes(state_account_id, state_region_name, message):
    queue = StandardQueue("jobs", state_region_name, state_account_id)
    payload = message("binary")
    payload["MessageAttributes"] = {"key": {"DataType": "Binary", "BinaryValue": b"\x00\xff"}}
    item = queue.put(payload)
    queue.receive(visibility_timeout=120)
    delayed = queue.put(message("delayed"), delay_seconds=120)
    restored = restart(queue, state_account_id, state_region_name)
    assert not restored.receive().successful
    assert len(restored.delayed) == len(restored.inflight) == 1

    item.visibility_deadline = time.time() - 1
    delayed.created -= 130
    restored = restart(queue, state_account_id, state_region_name)
    redelivered, released = restored.receive(2).successful
    assert redelivered.receive_count == 2
    assert redelivered.message["MessageAttributes"]["key"]["BinaryValue"] == b"\x00\xff"
    assert released.message["Body"] == "delayed"


def test_queue_snapshot_after_purge(tmp_path, state_account_id, state_region_name, message):
    stores = AccountRegionBundle("sqs", SqsStore)
    store = stores[state_account_id][state_region_name]
    queue = StandardQueue("jobs", state_region_name, state_account_id)
    store.queues[queue.name] = queue
    queue.put(message("discard"))
    queue.clear()
    snapshot = RegionalSnapshot(
        JsonSnapshot(tmp_path / "queues.json"), stores, sqs.dump_store, sqs.load_store
    )
    snapshot.save()
    stores.reset()
    snapshot.load()
    assert not stores[state_account_id][state_region_name].queues["jobs"].receive().successful


def test_subscription_filters_and_tokens(state_account_id, state_region_name):
    stores = AccountRegionBundle("sns", SnsStore)
    store = stores[state_account_id][state_region_name]
    store.topics["topic"] = {"subscriptions": ["sub"]}
    store.subscriptions["sub"] = {"FilterPolicy": '{"kind":["keep"]}'}
    store.subscription_tokens.update({"active": "sub", "deleted": "gone"})
    store.tags.update_tags("topic", {"env": "test"})
    data = json.loads(json.dumps(sns.dump_store(store)))
    stores.reset()
    restored = stores[state_account_id][state_region_name]
    sns.load_store(restored, data)
    assert restored.subscription_filter_policy == {"sub": {"kind": ["keep"]}}
    assert restored.subscription_tokens == {"active": "sub"}
    assert restored.tags.get_tags("topic") == {"env": "test"}
