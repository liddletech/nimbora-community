"""Exercise DynamoDB Streams with fresh iterators against the local gateway."""

import json
import os
import sys
import time
from uuid import NAMESPACE_DNS, uuid5

import boto3

phase = sys.argv[1]
session_v2 = os.environ.get("PROVIDER_OVERRIDE_DYNAMODB") == "v2"
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
regions = [r for r in session.get_available_regions("dynamodb") if r.startswith("eu-")]
endpoint = "http://localhost:4566"
ddb, streams, ssm = [
    session.client(service, region_name=regions[0], endpoint_url=endpoint)
    for service in ("dynamodb", "dynamodbstreams", "ssm")
]
table = "StreamRecovery"
parameter = "/checks/dynamodbstreams"
key = {"pk": {"S": "order"}}


def put(value: str) -> None:
    ddb.put_item(TableName=table, Item={**key, "value": {"S": value}})


def read(arn: str, shard: str, after: str | None = None) -> dict:
    options = {"ShardIteratorType": "TRIM_HORIZON"}
    if after:
        options = {"ShardIteratorType": "AFTER_SEQUENCE_NUMBER", "SequenceNumber": after}
    cursor = streams.get_shard_iterator(StreamArn=arn, ShardId=shard, **options)["ShardIterator"]
    expected = 2 if phase == "restart" and not after else 1
    records = []
    for _ in range(40):
        response = streams.get_records(ShardIterator=cursor)
        records.extend(response["Records"])
        if len(records) >= expected:
            assert len(records) == expected, records
            return records[0]
        if not (cursor := response.get("NextShardIterator")):
            break
        time.sleep(0.25)
    raise TimeoutError(f"{phase}: received {len(records)} of {expected} records on {shard}")


if phase == "upgrade":
    ddb.create_table(
        TableName=table,
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST",
        StreamSpecification={"StreamEnabled": True, "StreamViewType": "NEW_AND_OLD_IMAGES"},
    )
    put("before")

tenant = boto3.Session(
    aws_access_key_id=str(uuid5(NAMESPACE_DNS, "tenant.example.test").int)[:12],
    aws_secret_access_key="test",
)
for owner, region in ((session, regions[1]), (tenant, regions[0])):
    other = owner.client("dynamodbstreams", region_name=region, endpoint_url=endpoint)
    assert not other.list_streams(TableName=table)["Streams"]

listed = streams.list_streams(TableName=table)["Streams"]
if phase == "deleted":
    assert table not in ddb.list_tables()["TableNames"]
    if session_v2:
        for entry in listed:
            info = streams.describe_stream(StreamArn=entry["StreamArn"])["StreamDescription"]
            assert info["StreamStatus"] == "DISABLED", info
    else:
        assert not listed
else:
    arn = ddb.describe_table(TableName=table)["Table"]["LatestStreamArn"]
    assert [item["StreamArn"] for item in listed] == [arn], listed
    description = streams.describe_stream(StreamArn=arn)["StreamDescription"]
    assert description["StreamViewType"] == "NEW_AND_OLD_IMAGES"
    shard = description["Shards"][0]["ShardId"]
    first = read(arn, shard)
    assert first["eventName"] == "INSERT"
    assert first["dynamodb"]["NewImage"] == {**key, "value": {"S": "before"}}
    sequence = first["dynamodb"]["SequenceNumber"]
    identity = [arn, shard, first["eventID"], sequence]
    if phase == "upgrade":
        ssm.put_parameter(Name=parameter, Type="String", Value=json.dumps(identity))
    else:
        assert identity == json.loads(ssm.get_parameter(Name=parameter)["Parameter"]["Value"])
    if phase == "recover":
        put("after")
    if phase in ("recover", "restart"):
        second = read(arn, shard, sequence)
        assert second["eventName"] == "MODIFY"
        assert second["dynamodb"]["OldImage"] == first["dynamodb"]["NewImage"]
        assert second["dynamodb"]["NewImage"]["value"]["S"] == "after"
        assert int(second["dynamodb"]["SequenceNumber"]) > int(sequence)
    if phase == "restart":
        if not session_v2 and os.environ.get("CHECK_STREAM_LIFECYCLE"):
            ddb.update_table(TableName=table, StreamSpecification={"StreamEnabled": False})
            assert not streams.list_streams(TableName=table)["Streams"]
            ddb.update_table(
                TableName=table,
                StreamSpecification={"StreamEnabled": True, "StreamViewType": "KEYS_ONLY"},
            )
            replacement = streams.list_streams(TableName=table)["Streams"][0]["StreamArn"]
            assert replacement != arn
            assert (
                streams.describe_stream(StreamArn=replacement)["StreamDescription"][
                    "StreamViewType"
                ]
                == "KEYS_ONLY"
            )
        ddb.delete_table(TableName=table)
print("PASS DynamoDB Streams identity, records, sequence numbers and isolation", phase)
