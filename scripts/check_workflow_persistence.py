"""Exercise routing, execution history and frozen REST APIs in an isolated test volume."""

import json
import sys
import time
from pathlib import Path
from urllib.request import urlopen

import boto3

phase = sys.argv[1]
endpoint = "http://localhost:4566"
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
region = next(r for r in session.get_available_regions("s3") if r.startswith("eu-"))
events, sfn, api, sqs = [
    session.client(s, region_name=region, endpoint_url=endpoint)
    for s in ("events", "stepfunctions", "apigateway", "sqs")
]
bus = "orders"
rule = {"EventBusName": bus, "Rule": "deliver"}
name = "workflow"
if phase == "deleted":
    assert bus not in [b["Name"] for b in events.list_event_buses()["EventBuses"]]
    assert not sfn.list_state_machines()["stateMachines"]
    assert not api.get_rest_apis().get("items")
    print("PASS workflow deletion after recreation")
    sys.exit()

# Test the data plane before any API Gateway management call after SIGKILL.
api_file = Path("/var/lib/localstack/test-rest-api")
if phase == "restart":
    with urlopen(
        f"{endpoint}/_aws/execute-api/{api_file.read_text()}/prod/test", timeout=10
    ) as response:
        assert json.load(response) == {"version": "live"}

queue_lookup = sqs.create_queue if phase == "upgrade" else sqs.get_queue_url
queue = queue_lookup(QueueName="workflow")["QueueUrl"]
arn = sqs.get_queue_attributes(QueueUrl=queue, AttributeNames=["QueueArn"])["Attributes"][
    "QueueArn"
]
definition = json.dumps({"StartAt": "Done", "States": {"Done": {"Type": "Pass", "End": True}}})
if phase == "upgrade":
    role = f"arn:{arn.split(':')[1]}:iam::{arn.split(':')[4]}:role/worker"
    sfn.create_state_machine(name=name, definition=definition, roleArn=role)
machine = sfn.list_state_machines()["stateMachines"][0]["stateMachineArn"]
assert json.loads(sfn.describe_state_machine(stateMachineArn=machine)["definition"]) == json.loads(
    definition
)
if phase == "upgrade":
    events.create_event_bus(Name=bus)
    events.put_rule(
        EventBusName=bus, Name=rule["Rule"], EventPattern=json.dumps({"source": ["demo"]})
    )
    targets = [{"Id": "out", "Arn": arn}, {"Id": "flow", "Arn": machine, "RoleArn": role}]
    assert events.put_targets(**rule, Targets=targets)["FailedEntryCount"] == 0
assert {t["Id"]: t["Arn"] for t in events.list_targets_by_rule(**rule)["Targets"]} == {
    "out": arn,
    "flow": machine,
}
events.put_events(
    Entries=[
        {
            "EventBusName": bus,
            "Source": "demo",
            "DetailType": "order",
            "Detail": json.dumps({"phase": phase}),
        }
    ]
)
messages = sqs.receive_message(QueueUrl=queue, WaitTimeSeconds=8)["Messages"]
event = json.loads(messages[0]["Body"])
assert event["detail"] == {"phase": phase}
for _ in range(100):
    runs = sfn.list_executions(stateMachineArn=machine, statusFilter="SUCCEEDED")["executions"]
    if run := next((r for r in runs if r["name"] == event["id"]), None):
        break
    time.sleep(0.1)
else:
    raise AssertionError(f"Missing successful workflow for {event['id']}")
output = sfn.describe_execution(executionArn=run["executionArn"])["output"]
assert json.loads(output) == event
sqs.delete_message(QueueUrl=queue, ReceiptHandle=messages[0]["ReceiptHandle"])
print("PASS EventBridge delivery", phase, flush=True)

if phase == "upgrade":
    sfn.start_execution(stateMachineArn=machine, name="original", input='{"ok":true}')
executions = {e["name"]: e for e in sfn.list_executions(stateMachineArn=machine)["executions"]}
execution = executions["original"]["executionArn"]
for _ in range(100):
    result = sfn.describe_execution(executionArn=execution)
    if result["status"] != "RUNNING":
        break
    time.sleep(0.1)
assert result["status"] == "SUCCEEDED", result
assert json.loads(result["output"]) == {"ok": True}
assert (
    sfn.get_execution_history(executionArn=execution)["events"][-1]["type"] == "ExecutionSucceeded"
)
if phase == "recover":
    # Start a long-running execution before the forced restart, then restore the original definition.
    waiting = json.dumps(
        {"StartAt": "Wait", "States": {"Wait": {"Type": "Wait", "Seconds": 3600, "End": True}}}
    )
    sfn.update_state_machine(stateMachineArn=machine, definition=waiting)
    sfn.start_execution(stateMachineArn=machine, name="interrupted")
    sfn.update_state_machine(stateMachineArn=machine, definition=definition)
elif phase == "restart":
    assert executions["interrupted"]["status"] == "ABORTED", executions
    interrupted = executions["interrupted"]["executionArn"]
    assert (
        sfn.get_execution_history(executionArn=interrupted)["events"][-1]["type"]
        == "ExecutionAborted"
    )
print("PASS Step Functions history", phase, flush=True)

if phase == "upgrade":
    api.create_rest_api(name="orders")
api_id = api.get_rest_apis()["items"][0]["id"]
if phase == "recover":
    api_file.write_text(api_id)
resources = api.get_resources(restApiId=api_id)["items"]
if phase == "upgrade":
    resource = api.create_resource(restApiId=api_id, parentId=resources[0]["id"], pathPart="test")
else:
    resource = next(r for r in resources if r["path"] == "/test")
method = {"restApiId": api_id, "resourceId": resource["id"], "httpMethod": "GET"}
if phase == "upgrade":
    api.put_method(**method, authorizationType="NONE")
    api.put_integration(
        **method, type="MOCK", requestTemplates={"application/json": '{"statusCode":200}'}
    )
    api.put_method_response(**method, statusCode="200")
    api.put_integration_response(
        **method, statusCode="200", responseTemplates={"application/json": '{"version":"live"}'}
    )
    api.create_deployment(restApiId=api_id, stageName="prod")
    api.put_integration_response(
        **method, statusCode="200", responseTemplates={"application/json": '{"version":"draft"}'}
    )
assert api.get_integration(**method)["type"] == "MOCK"
assert (
    "draft"
    in api.get_integration_response(**method, statusCode="200")["responseTemplates"][
        "application/json"
    ]
)
stage = api.get_stage(restApiId=api_id, stageName="prod")
assert stage["deploymentId"] == api.get_deployments(restApiId=api_id)["items"][0]["id"]
with urlopen(f"{endpoint}/_aws/execute-api/{api_id}/prod/test", timeout=10) as response:
    assert json.load(response) == {"version": "live"}
print("PASS frozen REST deployment", phase, flush=True)
if phase == "restart":
    api.delete_rest_api(restApiId=api_id)
    sfn.delete_state_machine(stateMachineArn=machine)
    events.remove_targets(**rule, Ids=["out", "flow"])
    events.delete_rule(Name=rule["Rule"], EventBusName=bus)
    events.delete_event_bus(Name=bus)
