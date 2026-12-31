"""Verify Kinesis record identity across resharding and offline recovery."""

import json
import sys
from uuid import NAMESPACE_DNS, uuid5

import boto3

phase = sys.argv[1]
endpoint = "http://localhost:4566"
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
regions = [r for r in session.get_available_regions("kinesis") if r.startswith("eu-")]
region = regions[0]
client = session.client("kinesis", region_name=region, endpoint_url=endpoint)
ssm = session.client("ssm", region_name=region, endpoint_url=endpoint)
name = "recovery-stream"
parameter = "/checks/kinesis"


def wait_active() -> None:
    client.get_waiter("stream_exists").wait(
        StreamName=name, WaiterConfig={"Delay": 1, "MaxAttempts": 30}
    )


def put(value: bytes) -> dict:
    response = client.put_record(
        StreamName=name, Data=value, PartitionKey="events", ExplicitHashKey="1"
    )
    return {k: response[k] for k in ("SequenceNumber", "ShardId")}


def describe() -> dict:
    return client.describe_stream(StreamName=name)["StreamDescription"]


def read(shard: str) -> list:
    iterator = client.get_shard_iterator(
        StreamName=name, ShardId=shard, ShardIteratorType="TRIM_HORIZON"
    )["ShardIterator"]
    return [
        (r["SequenceNumber"], r["PartitionKey"], r["Data"])
        for r in client.get_records(ShardIterator=iterator)["Records"]
    ]


if phase == "upgrade":
    client.create_stream(StreamName=name, ShardCount=1)
    wait_active()
    client.increase_stream_retention_period(StreamName=name, RetentionPeriodHours=48)
    wait_active()
    client.add_tags_to_stream(StreamName=name, Tags={"stage": "test"})
    parent = put(b"before-split")
    client.split_shard(
        StreamName=name, ShardToSplit=parent["ShardId"], NewStartingHashKey=str(2**127)
    )
    wait_active()
    child = put(b"\x00after-split")
    batch = client.put_records(
        StreamName=name,
        Records=[{"PartitionKey": "events", "Data": b"batch", "ExplicitHashKey": "1"}],
    )
    assert batch["FailedRecordCount"] == 0
    saved = {
        "parent": parent,
        "child": child,
        "batch": batch["Records"][0],
        "arn": describe()["StreamARN"],
    }
    ssm.put_parameter(Name=parameter, Type="String", Value=json.dumps(saved))

tenant = boto3.Session(
    aws_access_key_id=str(uuid5(NAMESPACE_DNS, "tenant.example.test").int)[:12],
    aws_secret_access_key="test",
)
for owner, location in ((tenant, region), (session, regions[1])):
    other = owner.client("kinesis", region_name=location, endpoint_url=endpoint)
    assert name not in other.list_streams()["StreamNames"]

if phase == "deleted":
    assert name not in client.list_streams()["StreamNames"]
else:
    saved = json.loads(ssm.get_parameter(Name=parameter)["Parameter"]["Value"])
    stream = describe()
    assert stream["StreamARN"] == saved["arn"] and stream["RetentionPeriodHours"] == 48
    assert {"Key": "stage", "Value": "test"} in client.list_tags_for_stream(StreamName=name)["Tags"]
    parent, child = saved["parent"], saved["child"]
    assert len([s for s in stream["Shards"] if s.get("ParentShardId") == parent["ShardId"]]) == 2
    assert read(parent["ShardId"]) == [(parent["SequenceNumber"], "events", b"before-split")]
    expected = [
        (child["SequenceNumber"], "events", b"\x00after-split"),
        (saved["batch"]["SequenceNumber"], "events", b"batch"),
    ]
    if phase == "restart":
        expected.append((saved["next"]["SequenceNumber"], "events", b"restored"))
    actual = read(child["ShardId"])
    assert actual == expected, (actual, expected)
    if phase == "recover":
        saved["next"] = put(b"restored")
        assert int(saved["next"]["SequenceNumber"]) > int(saved["batch"]["SequenceNumber"])
        ssm.put_parameter(Name=parameter, Type="String", Value=json.dumps(saved), Overwrite=True)
    if phase == "restart":
        client.delete_stream(StreamName=name)
print("PASS Kinesis shard topology, records, retention and isolation", phase)
