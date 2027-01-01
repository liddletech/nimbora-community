"""Verify SQS mapping metadata without a Docker socket or function invocation."""

import sys

import boto3

phase = sys.argv[1]
endpoint = "http://localhost:4566"
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
region = next(r for r in session.get_available_regions("s3") if r.startswith("eu-"))
functions, sqs, ssm = [
    session.client(service, region_name=region, endpoint_url=endpoint)
    for service in ("lambda", "sqs", "ssm")
]
parameter = "/checks/sqs-mapping"
url = sqs.get_queue_url(QueueName="events")["QueueUrl"]
source = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])["Attributes"][
    "QueueArn"
]
filters = {"Filters": [{"Pattern": '{"body":{"kind":["order"]}}'}]}
if phase == "upgrade":
    mapping = functions.create_event_source_mapping(
        FunctionName="demo",
        EventSourceArn=source,
        Enabled=False,
        BatchSize=2,
        MaximumBatchingWindowInSeconds=1,
        FilterCriteria=filters,
        FunctionResponseTypes=["ReportBatchItemFailures"],
        Tags={"stage": "recovery"},
    )
    ssm.put_parameter(Name=parameter, Type="String", Value=mapping["UUID"])
uid = ssm.get_parameter(Name=parameter)["Parameter"]["Value"]
mappings = functions.list_event_source_mappings(EventSourceArn=source)["EventSourceMappings"]
if phase == "deleted":
    assert not mappings
else:
    assert [m["UUID"] for m in mappings] == [uid]
    mapping = functions.get_event_source_mapping(UUID=uid)
    assert mapping["State"] == "Disabled" and mapping["EventSourceArn"] == source
    assert mapping["FilterCriteria"] == filters
    assert mapping["FunctionResponseTypes"] == ["ReportBatchItemFailures"]
    assert mapping["BatchSize"] == (3 if phase == "restart" else 2)
    assert mapping["MaximumBatchingWindowInSeconds"] == 1
    assert functions.list_tags(Resource=mapping["EventSourceMappingArn"])["Tags"] == {
        "stage": "recovery"
    }
    if phase == "recover":
        functions.update_event_source_mapping(UUID=uid, BatchSize=3)
    if phase == "restart":
        functions.delete_event_source_mapping(UUID=uid)
print("PASS Lambda SQS mapping", phase)
