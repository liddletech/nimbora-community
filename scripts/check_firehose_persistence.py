"""Check Direct PUT recovery against the shared disposable S3 bucket."""

import json
import sys
from uuid import uuid4

import boto3

phase = sys.argv[1]
endpoint = "http://localhost:4566"
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
regions = [r for r in session.get_available_regions("firehose") if r.startswith("eu-")]
region = regions[0]
client = session.client("firehose", region_name=region, endpoint_url=endpoint)
ssm = session.client("ssm", region_name=region, endpoint_url=endpoint)
s3 = session.client("s3", region_name=region, endpoint_url=endpoint)
bucket = "beta-example"
name = "recovery-delivery"
parameter = "/checks/firehose"
prefix = "deliveries/"


def describe() -> dict:
    return client.describe_delivery_stream(DeliveryStreamName=name)["DeliveryStreamDescription"]


def objects() -> list:
    return s3.list_objects_v2(Bucket=bucket, Prefix=prefix).get("Contents", [])


if phase == "upgrade":
    arn = ssm.get_parameter(Name="/demo/key")["Parameter"]["ARN"].split(":")
    client.create_delivery_stream(
        DeliveryStreamName=name,
        ExtendedS3DestinationConfiguration={
            "BucketARN": f"arn:{arn[1]}:s3:::{bucket}",
            "RoleARN": f"arn:{arn[1]}:iam::{arn[4]}:role/firehose",
            "Prefix": "old/",
        },
        Tags=[{"Key": "temporary", "Value": "yes"}],
    )
    stream = describe()
    destination_id = stream["Destinations"][0]["DestinationId"]
    client.update_destination(
        DeliveryStreamName=name,
        CurrentDeliveryStreamVersionId=stream["VersionId"],
        DestinationId=destination_id,
        ExtendedS3DestinationUpdate={"Prefix": prefix},
    )
    client.tag_delivery_stream(DeliveryStreamName=name, Tags=[{"Key": "stage", "Value": "test"}])
    client.untag_delivery_stream(DeliveryStreamName=name, TagKeys=["temporary"])
    ssm.put_parameter(Name=parameter, Type="String", Value=destination_id)

tenant = boto3.Session(aws_access_key_id=str(uuid4().int)[:12], aws_secret_access_key="test")
for owner, location in ((tenant, region), (session, regions[1])):
    other = owner.client("firehose", region_name=location, endpoint_url=endpoint)
    assert name not in other.list_delivery_streams()["DeliveryStreamNames"]

if phase == "deleted":
    assert name not in client.list_delivery_streams()["DeliveryStreamNames"]
else:
    dest = describe()["Destinations"][0]
    assert dest["DestinationId"] == ssm.get_parameter(Name=parameter)["Parameter"]["Value"]
    assert dest["ExtendedS3DestinationDescription"]["Prefix"] == prefix
    assert client.list_tags_for_delivery_stream(DeliveryStreamName=name)["Tags"] == [
        {"Key": "stage", "Value": "test"}
    ]
    if phase == "recover":
        assert not objects()
        stack_region = next(r for r in session.get_available_regions("s3") if r.startswith("eu-"))
        cfn, sqs, params = [
            session.client(service, region_name=stack_region, endpoint_url=endpoint)
            for service in ("cloudformation", "sqs", "ssm")
        ]
        original = json.loads(params.get_parameter(Name="/restart/identity")["Parameter"]["Value"])
        export = next(e for e in cfn.list_exports()["Exports"] if e["Name"] == "restart-url")
        url = export["Value"]
        assert url == original["url"]
        assert export["ExportingStackId"] == original["stack"]
        marker = str(uuid4())
        sent = sqs.send_message(QueueUrl=url, MessageBody=marker)
        (message,) = sqs.receive_message(QueueUrl=url, WaitTimeSeconds=5)["Messages"]
        assert message["MessageId"] == sent["MessageId"]
        assert message["Body"] == marker
        client.put_record(DeliveryStreamName=name, Record={"Data": message["Body"].encode()})
        ssm.put_parameter(Name="/checks/delivery", Type="String", Value=marker)
    if phase in ("recover", "restart"):
        (obj,) = objects()
        expected = ssm.get_parameter(Name="/checks/delivery")["Parameter"]["Value"]
        assert s3.get_object(Bucket=bucket, Key=obj["Key"])["Body"].read() == expected.encode()
    if phase == "recover":
        sqs.delete_message(QueueUrl=url, ReceiptHandle=message["ReceiptHandle"])
        print("PASS restored stack export to SQS and Firehose delivery to S3")
    if phase == "restart":
        client.delete_delivery_stream(DeliveryStreamName=name)
print("PASS Firehose", phase)
