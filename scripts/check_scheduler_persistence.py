"""Exercise Scheduler through the offline gateway across container recreation."""

import json
import sys
from uuid import NAMESPACE_DNS, uuid5

import boto3

from localstack.utils.aws.arns import iam_role_arn

phase = sys.argv[1]
endpoint = "http://localhost:4566"
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
regions = [r for r in session.get_available_regions("s3") if r.startswith("eu-")]
region = regions[0]
cfn, scheduler, sqs = [
    session.client(service, region_name=region, endpoint_url=endpoint)
    for service in ("cloudformation", "scheduler", "sqs")
]
queue = sqs.get_queue_url(QueueName="events")["QueueUrl"]
arn = sqs.get_queue_attributes(QueueUrl=queue, AttributeNames=["QueueArn"])["Attributes"][
    "QueueArn"
]
stack = "scheduler-check"
group = "persisted-jobs"
target = {
    "Arn": arn,
    "RoleArn": iam_role_arn("jobs", arn.split(":")[4], region),
    "Input": "private-scheduler-payload",
    "RetryPolicy": {"MaximumRetryAttempts": 2, "MaximumEventAgeInSeconds": 120},
}
properties = {
    "Name": "daily",
    "GroupName": group,
    "Target": target,
    "ScheduleExpression": "cron(0 8 * * ? *)",
    "ScheduleExpressionTimezone": "Europe/Paris",
    "State": "DISABLED",
    "FlexibleTimeWindow": {"Mode": "FLEXIBLE", "MaximumWindowInMinutes": 10},
}
template = {
    "Resources": {
        "Jobs": {"Type": "AWS::Scheduler::ScheduleGroup", "Properties": {"Name": group}},
        "Daily": {
            "Type": "AWS::Scheduler::Schedule",
            "DependsOn": "Jobs",
            "Properties": properties,
        },
    }
}


def wait(operation: str) -> None:
    cfn.get_waiter(f"stack_{operation}_complete").wait(
        StackName=stack, WaiterConfig={"Delay": 1, "MaxAttempts": 45}
    )


if phase == "upgrade":
    cfn.create_stack(StackName=stack, TemplateBody=json.dumps(template))
    wait("create")
    group_arn = scheduler.get_schedule_group(Name=group)["Arn"]
    scheduler.tag_resource(ResourceArn=group_arn, Tags=[{"Key": "env", "Value": "dev"}])

if phase == "deleted":
    assert group not in {g["Name"] for g in scheduler.list_schedule_groups()["ScheduleGroups"]}
else:
    group_arn = scheduler.get_schedule_group(Name=group)["Arn"]
    assert scheduler.list_tags_for_resource(ResourceArn=group_arn)["Tags"] == [
        {"Key": "env", "Value": "dev"}
    ]
    current = scheduler.get_schedule(Name="daily", GroupName=group)
    assert all(current[k] == v for k, v in properties.items()), current
    assert cfn.describe_stacks(StackName=stack)["Stacks"][0]["StackStatus"] == "CREATE_COMPLETE"

tenant = boto3.Session(
    aws_access_key_id=str(uuid5(NAMESPACE_DNS, "tenant.example.test").int)[:12],
    aws_secret_access_key="test",
)
for index, (owner, location) in enumerate(
    [(session, region), (session, regions[1]), (tenant, region)]
):
    client = owner.client("scheduler", region_name=location, endpoint_url=endpoint)
    config = {
        "Name": "daily",
        "ScheduleExpression": "rate(5 minutes)",
        "Target": target,
        "State": "ENABLED",
        "FlexibleTimeWindow": {"Mode": "OFF"},
        "Description": str(index),
    }
    if phase == "upgrade":
        client.create_schedule(**config)
    if phase == "deleted":
        assert "daily" not in {
            s["Name"] for s in client.list_schedules(GroupName="default")["Schedules"]
        }
        continue
    item = client.get_schedule(Name="daily")
    assert item["Description"] == str(index)
    assert item["State"] == ("DISABLED" if phase == "restart" else "ENABLED")
    if phase == "recover":
        client.update_schedule(**{**config, "State": "DISABLED"})
    if phase == "restart":
        client.delete_schedule(Name="daily")

if phase == "restart":
    cfn.delete_stack(StackName=stack)
    wait("delete")
print("PASS Scheduler configuration, isolation and stack", phase)
