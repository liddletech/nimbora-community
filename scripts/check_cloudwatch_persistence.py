"""Check recovered alarms and a fresh metric transition on the offline gateway."""

import json
import sys
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_DNS, uuid5

import boto3

phase = sys.argv[1]
endpoint = "http://localhost:4566"
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
regions = [r for r in session.get_available_regions("s3") if r.startswith("eu-")]
region = regions[0]
cw, cfn, sns, sqs = [
    session.client(service, region_name=region, endpoint_url=endpoint)
    for service in ("cloudwatch", "cloudformation", "sns", "sqs")
]
stack = "alarm-check"
name = "requests"
queue_lookup = sqs.create_queue if phase == "upgrade" else sqs.get_queue_url
queue = queue_lookup(QueueName="alarm-notifications")["QueueUrl"]
queue_arn = sqs.get_queue_attributes(QueueUrl=queue, AttributeNames=["QueueArn"])["Attributes"][
    "QueueArn"
]
if phase == "upgrade":
    topic = sns.create_topic(Name="alarm-topic")["TopicArn"]
    sns.subscribe(TopicArn=topic, Protocol="sqs", Endpoint=queue_arn)
else:
    topic = next(
        t["TopicArn"] for t in sns.list_topics()["Topics"] if t["TopicArn"].endswith(":alarm-topic")
    )
dimensions = [{"Name": "stage", "Value": "dev"}]
config = {
    "AlarmName": name,
    "MetricName": "Requests",
    "Namespace": "Persistence",
    "Period": 10,
    "EvaluationPeriods": 1,
    "Statistic": "Sum",
    "Threshold": 5,
    "ComparisonOperator": "GreaterThanThreshold",
    "Dimensions": dimensions,
    "AlarmActions": [topic],
    "TreatMissingData": "ignore",
}
disabled = {**config, "AlarmName": "muted", "Period": 60}


def wait(operation: str) -> None:
    cfn.get_waiter(f"stack_{operation}_complete").wait(
        StackName=stack, WaiterConfig={"Delay": 1, "MaxAttempts": 45}
    )


def alarms(client, alarm_name: str) -> list:
    return client.describe_alarms(AlarmNames=[alarm_name])["MetricAlarms"]


if phase == "upgrade":
    template = {"Resources": {"Muted": {"Type": "AWS::CloudWatch::Alarm", "Properties": disabled}}}
    cfn.create_stack(StackName=stack, TemplateBody=json.dumps(template))
    wait("create")
    cw.disable_alarm_actions(AlarmNames=["muted"])
    cw.set_alarm_state(AlarmName="muted", StateValue="ALARM", StateReason="disabled")
    cw.put_metric_alarm(**config, Tags=[{"Key": "env", "Value": "local"}])

tenant = boto3.Session(
    aws_access_key_id=str(uuid5(NAMESPACE_DNS, "tenant.example.test").int)[:12],
    aws_secret_access_key="test",
)
for i, (owner, location) in enumerate([(tenant, region), (session, regions[1])]):
    client = owner.client("cloudwatch", region_name=location, endpoint_url=endpoint)
    if phase == "upgrade":
        client.put_metric_alarm(
            **{**config, "Threshold": 100 + i, "AlarmActions": [], "Period": 60}
        )
    if phase == "deleted":
        assert not alarms(client, name)
        continue
    assert alarms(client, name)[0]["Threshold"] == 100 + i
    if phase == "restart":
        client.delete_alarms(AlarmNames=[name])

if phase == "deleted":
    assert not alarms(cw, name) and not alarms(cw, "muted")
else:
    (current,) = alarms(cw, name)
    assert all(current[k] == v for k, v in config.items()), current
    assert cw.list_tags_for_resource(ResourceARN=current["AlarmArn"])["Tags"] == [
        {"Key": "env", "Value": "local"}
    ]
    (muted,) = alarms(cw, "muted")
    assert not muted["ActionsEnabled"] and muted["StateValue"] == "ALARM"
    assert current["StateValue"] == ("ALARM" if phase == "restart" else "INSUFFICIENT_DATA")
    assert not sqs.receive_message(QueueUrl=queue).get("Messages")
parent = "requests-parent"
metric = {"MetricName": "Archived", "Dimensions": dimensions, "Unit": "Count"}
if phase == "advanced":
    sample = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(minutes=10)
    cw.put_metric_data(
        Namespace=config["Namespace"],
        MetricData=[{**metric, "Timestamp": sample, "Value": v} for v in (2, 8)],
    )
    cw.put_composite_alarm(
        AlarmName=parent,
        AlarmRule=f'ALARM("{current["AlarmArn"]}")',
        AlarmDescription=sample.isoformat(),
        ActionsEnabled=False,
        AlarmActions=[topic],
        Tags=[{"Key": "kind", "Value": "parent"}],
    )
    for state in ("OK", "ALARM"):
        cw.set_alarm_state(AlarmName="muted", StateValue=state, StateReason="disabled")

if phase in ("advanced", "recover", "restart", "deleted"):
    parents = cw.describe_alarms(AlarmNames=[parent], AlarmTypes=["CompositeAlarm"])[
        "CompositeAlarms"
    ]
    history = cw.describe_alarm_history(AlarmName=parent)["AlarmHistoryItems"]
    expected = ["OK", "ALARM"] if phase in ("restart", "deleted") else ["OK"]
    assert [json.loads(h["HistoryData"])["newState"]["stateValue"] for h in history] == expected, (
        history
    )
    if phase == "deleted":
        assert not parents
    else:
        (restored,) = parents
        assert restored["StateValue"] == expected[-1]
        assert restored["AlarmRule"] == f'ALARM("{current["AlarmArn"]}")'
        assert not restored["ActionsEnabled"] and restored["AlarmActions"] == [topic]
        assert cw.list_tags_for_resource(ResourceARN=restored["AlarmArn"])["Tags"] == [
            {"Key": "kind", "Value": "parent"}
        ]
        sample = datetime.fromisoformat(restored["AlarmDescription"])
        (point,) = cw.get_metric_statistics(
            **metric,
            Namespace=config["Namespace"],
            StartTime=sample,
            EndTime=sample + timedelta(minutes=1),
            Period=60,
            Statistics=["Sum", "Average", "SampleCount"],
        )["Datapoints"]
        assert point == {
            "Timestamp": sample,
            "Sum": 10,
            "Average": 5,
            "SampleCount": 2,
            "Unit": "Count",
        }, point
    print("PASS CloudWatch composite and history", phase)

if phase == "recover":
    cw.put_metric_data(
        Namespace=config["Namespace"],
        MetricData=[
            {
                "MetricName": config["MetricName"],
                "Dimensions": dimensions,
                "Value": 10,
                "StorageResolution": 1,
            }
        ],
    )
    messages = sqs.receive_message(QueueUrl=queue, WaitTimeSeconds=20, MaxNumberOfMessages=10).get(
        "Messages", []
    )
    (message,) = messages
    event = json.loads(json.loads(message["Body"])["Message"])
    assert event["AlarmName"] == name and event["NewStateValue"] == "ALARM"
    sqs.delete_message(QueueUrl=queue, ReceiptHandle=message["ReceiptHandle"])
    assert not sqs.receive_message(QueueUrl=queue, WaitTimeSeconds=2).get("Messages")
if phase == "restart":
    cw.delete_alarms(AlarmNames=[parent])
    cw.delete_alarms(AlarmNames=[name])
    cfn.delete_stack(StackName=stack)
    wait("delete")
print("PASS CloudWatch alarm state, actions, isolation and stack", phase)
