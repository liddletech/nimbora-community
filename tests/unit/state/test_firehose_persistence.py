import json
from datetime import datetime

import pytest

from localstack.services.firehose.models import FirehoseStore
from localstack.services.stores import AccountRegionBundle
from localstack.state.snapshot_io import SnapshotCorrupt
from localstack.utils.aws.arns import firehose_stream_arn


@pytest.fixture
def stream_store(state_account_id, state_region_name):
    store = AccountRegionBundle("firehose", FirehoseStore)[state_account_id][state_region_name]
    arn = firehose_stream_arn("logs", state_account_id, state_region_name)
    store.delivery_streams["logs"] = {
        "DeliveryStreamName": "logs",
        "DeliveryStreamARN": arn,
        "DeliveryStreamType": "DirectPut",
        "DeliveryStreamStatus": "ACTIVE",
        "HasMoreDestinations": False,
        "VersionId": "1",
        "CreateTimestamp": datetime.now(),
        "Source": None,
        "Destinations": [
            {
                "DestinationId": "dest",
                "S3DestinationDescription": None,
                "ExtendedS3DestinationDescription": {
                    "BucketARN": "arn:aws:s3:::test-bucket",
                    "RoleARN": f"arn:aws:iam::{state_account_id}:role/firehose",
                    "Prefix": "logs/",
                },
            }
        ],
    }
    store.tags.update_tags(arn, {"team": "ops"})
    return store


@pytest.mark.parametrize("basic", [True, False])
def test_restore(stream_store, state_account_id, state_region_name, basic):
    from localstack.services.firehose.persistence import dump_store, load_store

    if basic:
        dest = stream_store.delivery_streams["logs"]["Destinations"][0]
        dest["S3DestinationDescription"] = dest["ExtendedS3DestinationDescription"]
        dest["ExtendedS3DestinationDescription"] = None
    restored = AccountRegionBundle("firehose", FirehoseStore)[state_account_id][state_region_name]
    load_store(restored, json.loads(json.dumps(dump_store(stream_store))))
    assert restored.delivery_streams == stream_store.delivery_streams
    arn = restored.delivery_streams["logs"]["DeliveryStreamARN"]
    assert restored.tags.get_tags(arn) == {"team": "ops"}


def test_exclusions(stream_store):
    from localstack.services.firehose.persistence import dump_store

    stream = stream_store.delivery_streams["logs"]
    stream["DeliveryStreamType"] = "KinesisStreamAsSource"
    assert not dump_store(stream_store)
    stream["DeliveryStreamType"] = "DirectPut"
    stream["Destinations"][0]["HttpEndpointDestinationDescription"] = {"AccessKey": "secret"}
    assert not dump_store(stream_store)


@pytest.mark.parametrize("field", ["BucketARN", "RoleARN", "Prefix"])
def test_invalid_destination(stream_store, field):
    from localstack.services.firehose.persistence import dump_store, load_store

    data = dump_store(stream_store)
    data["logs"]["destination"][field] = 42
    with pytest.raises(SnapshotCorrupt):
        load_store(stream_store, data)
