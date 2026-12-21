"""Exercise stack and log recovery inside the disposable persistence test container."""

import json
import sys
import time

import boto3
from botocore.exceptions import ClientError

phase = sys.argv[1]
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
region = next(r for r in session.get_available_regions("s3") if r.startswith("eu-"))
cfn, logs, ssm, sqs = [
    session.client(service, region_name=region, endpoint_url="http://localhost:4566")
    for service in ("cloudformation", "logs", "ssm", "sqs")
]
name = "restart-stack"
group = "restart-logs"
stream = {"logGroupName": group, "logStreamName": "demo"}
parameter = "/restart/managed"
template = {
    "Parameters": {"Mode": {"Type": "String", "NoEcho": True}},
    "Resources": {
        "Setting": {
            "Type": "AWS::SSM::Parameter",
            "Properties": {"Type": "String", "Name": parameter, "Value": {"Ref": "Mode"}},
        },
        "Audit": {"Type": "AWS::Logs::LogGroup", "Properties": {"LogGroupName": "stack-audit"}},
        "Queue": {"Type": "AWS::SQS::Queue", "Properties": {"QueueName": "restart-managed"}},
    },
    "Outputs": {"QueueUrl": {"Value": {"Ref": "Queue"}, "Export": {"Name": "restart-url"}}},
}


def wait(operation):
    cfn.get_waiter(f"stack_{operation}_complete").wait(
        StackName=name, WaiterConfig={"Delay": 1, "MaxAttempts": 60}
    )


def identity():
    stack = cfn.describe_stacks(StackName=name)["Stacks"][0]
    resources = cfn.list_stack_resources(StackName=name)["StackResourceSummaries"]
    body = cfn.get_template(StackName=name)["TemplateBody"]
    assert (json.loads(body) if isinstance(body, str) else body) == template
    assert len(resources) == 3
    assert (
        logs.describe_log_groups(logGroupNamePrefix="stack-audit")["logGroups"][0]["logGroupName"]
        == "stack-audit"
    )
    assert stack["Parameters"][0]["ParameterValue"] == "****"
    assert stack["Tags"][0]["Value"] == "demo"
    url = sqs.get_queue_url(QueueName="restart-managed")["QueueUrl"]
    assert stack["Outputs"][0]["OutputValue"] == url
    assert cfn.list_exports()["Exports"][0]["Value"] == url
    return {
        "stack": stack["StackId"],
        "url": url,
        "ids": {r["LogicalResourceId"]: r["PhysicalResourceId"] for r in resources},
    }


def write(message):
    logs.put_log_events(
        **stream, logEvents=[{"timestamp": int(time.time() * 1000), "message": message}]
    )


if phase == "upgrade":
    logs.create_log_group(logGroupName=group, tags={"env": "demo"})
    logs.put_retention_policy(logGroupName=group, retentionInDays=7)
    logs.create_log_stream(**stream)
    write("first")
    cfn.create_stack(
        StackName=name,
        TemplateBody=json.dumps(template),
        Parameters=[{"ParameterKey": "Mode", "ParameterValue": "initial"}],
        Tags=[{"Key": "env", "Value": "demo"}],
    )
    wait("create")
    data = identity()
    data["event"] = cfn.describe_stack_events(StackName=name)["StackEvents"][0]["EventId"]
    data["log"] = logs.filter_log_events(logGroupName=group)["events"][0]["eventId"]
    ssm.put_parameter(Name="/restart/identity", Type="String", Value=json.dumps(data))
else:
    data = json.loads(ssm.get_parameter(Name="/restart/identity")["Parameter"]["Value"])
    if phase == "deleted":
        assert not logs.describe_log_groups(logGroupNamePrefix=group)["logGroups"]
        assert not logs.describe_log_groups(logGroupNamePrefix="stack-audit")["logGroups"]
        assert not cfn.list_exports()["Exports"]
        assert (
            cfn.describe_stacks(StackName=data["stack"])["Stacks"][0]["StackStatus"]
            == "DELETE_COMPLETE"
        )
        for client, method, kwargs, code in [
            (ssm, "get_parameter", {"Name": parameter}, "ParameterNotFound"),
            (
                sqs,
                "get_queue_url",
                {"QueueName": "restart-managed"},
                "AWS.SimpleQueueService.NonExistentQueue",
            ),
        ]:
            try:
                getattr(client, method)(**kwargs)
            except ClientError as exc:
                assert exc.response["Error"]["Code"] in (code, "QueueDoesNotExist"), exc
            else:
                raise AssertionError("Stack resource survived deletion")
        print("PASS stack and log deletion after recreation")
        sys.exit(0)
    events = logs.filter_log_events(logGroupName=group)["events"]
    assert events[0]["eventId"] == data.pop("log")
    assert [e["message"] for e in events] == (
        ["first"] if phase in ("baseline", "recover") else ["first", "second"]
    )
    assert logs.list_tags_log_group(logGroupName=group)["tags"] == {"env": "demo"}
    assert (
        logs.describe_log_groups(logGroupNamePrefix=group)["logGroups"][0]["retentionInDays"] == 7
    )
    assert data.pop("event") in {
        e["EventId"] for e in cfn.describe_stack_events(StackName=name)["StackEvents"]
    }
    assert identity() == data
    if phase == "recover":
        other = next(r for r in session.get_available_regions("cloudformation") if r != region)
        for service in ("cloudformation", "logs"):
            client = session.client(
                service, region_name=other, endpoint_url="http://localhost:4566"
            )
            if service == "cloudformation":
                assert not client.list_stacks()["StackSummaries"]
            else:
                assert not client.describe_log_groups(logGroupNamePrefix=group)["logGroups"]
        write("second")
        cfn.update_stack(
            StackName=name,
            TemplateBody=json.dumps(template),
            Parameters=[{"ParameterKey": "Mode", "ParameterValue": "updated"}],
        )
        wait("update")
        assert identity() == data
    expected = "initial" if phase == "baseline" else "updated"
    assert ssm.get_parameter(Name=parameter)["Parameter"]["Value"] == expected
    if phase == "restart":
        # Simulate a partial restore. Validation must fail before touching the queue.
        ssm.delete_parameter(Name=parameter)
        try:
            cfn.delete_stack(StackName=name)
        except ClientError as exc:
            assert "Cannot verify restored resource Setting" in str(exc), exc
        else:
            raise AssertionError("Deletion accepted a missing stack resource")
        assert sqs.get_queue_url(QueueName="restart-managed")["QueueUrl"] == data["url"]
        ssm.put_parameter(Name=parameter, Type="String", Value="updated")
        print("PASS missing resource detected before stack deletion")
        cfn.delete_stack(StackName=name)
        wait("delete")
        logs.delete_log_group(logGroupName=group)
print("PASS stack and logs", phase)
