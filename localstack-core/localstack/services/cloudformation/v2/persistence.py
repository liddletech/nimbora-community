"""Checkpoint CloudFormation v2 stacks without replaying deployment workers."""

import copy
import json
from datetime import datetime
from threading import RLock

from botocore.exceptions import ClientError

from localstack.aws.api.cloudformation import StackStatus
from localstack.aws.connect import connect_to
from localstack.services.cloudformation.engine.validations import ValidationError
from localstack.services.cloudformation.stores import CloudFormationStore
from localstack.services.cloudformation.v2.entities import Stack
from localstack.services.stores import AccountRegionBundle
from localstack.state.persistence import JsonSnapshot

_FIELDS = (
    "stack_name",
    "stack_id",
    "description",
    "parameters",
    "status",
    "status_reason",
    "creation_time",
    "deletion_time",
    "events",
    "capabilities",
    "enable_termination_protection",
    "template",
    "processed_template",
    "template_body",
    "tags",
    "resolved_parameters",
    "resolved_resources",
    "resolved_outputs",
    "resource_states",
    "resolved_exports",
    "change_set_id",
)
_INTERRUPTED = "Deployment interrupted by restart. Restore a consistent backup before continuing."


def _restore(account: str, region: str, record: dict) -> Stack:
    stack = Stack(
        account, region, {"StackName": record["stack_name"], "Parameters": record["parameters"]}
    )
    for field in _FIELDS:
        setattr(stack, field, record[field])
    stack.creation_time = datetime.fromisoformat(record["creation_time"])
    if record["deletion_time"]:
        stack.deletion_time = datetime.fromisoformat(record["deletion_time"])
    for event in stack.events:
        event["Timestamp"] = datetime.fromisoformat(event["Timestamp"])
    for resource in stack.resource_states.values():
        resource["Timestamp"] = datetime.fromisoformat(resource["Timestamp"])
    for resource in stack.resolved_resources.values():
        if timestamp := resource.get("LastUpdatedTimestamp"):
            resource["LastUpdatedTimestamp"] = datetime.fromisoformat(timestamp)
    stack.status = StackStatus(record["status"])
    if stack.status.endswith("_IN_PROGRESS"):
        failed = {
            "CREATE_IN_PROGRESS": StackStatus.CREATE_FAILED,
            "DELETE_IN_PROGRESS": StackStatus.DELETE_FAILED,
        }
        stack.set_stack_status(failed.get(stack.status, StackStatus.UPDATE_FAILED), _INTERRUPTED)
    return stack


class StackPersistence:
    def __init__(self, snapshot: JsonSnapshot):
        self.snapshot = snapshot
        self.lock = RLock()
        self.records = {}
        self.restored = set()

    def load(self, stores: AccountRegionBundle[CloudFormationStore]) -> None:
        self.records = self.snapshot.load() or {}
        for account, regions in self.records.items():
            for region, records in regions.items():
                for key, record in records.items():
                    stack = _restore(account, region, copy.deepcopy(record))
                    stores[account][region].stacks_v2[key] = stack
                    self.restored.add(key)

    def save(self, stack: Stack) -> None:
        # Other workers may be mutating their stacks. Keep their last frozen records.
        with self.lock:
            records = self.records.setdefault(stack.account_id, {}).setdefault(
                stack.region_name, {}
            )
            frozen = json.dumps(
                {name: getattr(stack, name) for name in _FIELDS}, default=datetime.isoformat
            )
            records[stack.stack_id] = json.loads(frozen)
            self.snapshot.save(self.records)

    def validate(self, stack: Stack) -> None:
        if stack.stack_id not in self.restored:
            return
        if stack.status_reason == _INTERRUPTED:
            raise ValidationError(_INTERRUPTED)
        clients = connect_to(aws_access_key_id=stack.account_id, region_name=stack.region_name)
        for logical_id, resource in stack.resolved_resources.items():
            props = resource.get("Properties") or {}
            try:
                if resource["Type"] == "AWS::SSM::Parameter":
                    clients.ssm.get_parameter(Name=props["Name"], WithDecryption=False)
                elif resource["Type"] == "AWS::Logs::LogGroup":
                    name = props["LogGroupName"]
                    groups = clients.logs.describe_log_groups(logGroupNamePrefix=name)["logGroups"]
                    if not any(group["logGroupName"] == name for group in groups):
                        raise ValidationError(f"Cannot verify restored resource {logical_id}")
                elif resource["Type"] == "AWS::KMS::Key":
                    key = clients.kms.describe_key(KeyId=props["KeyId"])["KeyMetadata"]
                    if key["Arn"] != props["Arn"] or key["KeyId"] != props["KeyId"]:
                        raise ValidationError(f"Restored key reference changed for {logical_id}")
                elif resource["Type"] == "AWS::KMS::Alias":
                    key = clients.kms.describe_key(KeyId=props["AliasName"])["KeyMetadata"]
                    if props["TargetKeyId"] not in (key["KeyId"], key["Arn"]):
                        raise ValidationError(f"Restored alias target changed for {logical_id}")
                elif resource["Type"] == "AWS::EC2::VPC":
                    vpcs = clients.ec2.describe_vpcs(VpcIds=[props["VpcId"]])["Vpcs"]
                    if len(vpcs) != 1 or vpcs[0]["VpcId"] != props["VpcId"]:
                        raise ValidationError(f"Restored VPC changed for {logical_id}")
                elif resource["Type"] in ("AWS::EC2::Subnet", "AWS::EC2::SecurityGroup"):
                    if resource["Type"] == "AWS::EC2::Subnet":
                        key = "SubnetId"
                        items = clients.ec2.describe_subnets(SubnetIds=[props[key]])["Subnets"]
                    else:
                        key = "GroupId"
                        items = clients.ec2.describe_security_groups(GroupIds=[props[key]])[
                            "SecurityGroups"
                        ]
                    if (
                        len(items) != 1
                        or items[0][key] != props[key]
                        or (props.get("VpcId") and items[0]["VpcId"] != props["VpcId"])
                    ):
                        raise ValidationError(
                            f"Restored network reference changed for {logical_id}"
                        )
                elif resource["Type"] == "AWS::CloudWatch::Alarm":
                    alarms = clients.cloudwatch.describe_alarms(AlarmNames=[props["AlarmName"]])[
                        "MetricAlarms"
                    ]
                    if len(alarms) != 1 or alarms[0]["AlarmArn"] != props["Arn"]:
                        raise ValidationError(f"Restored alarm reference changed for {logical_id}")
                elif resource["Type"] == "AWS::Scheduler::ScheduleGroup":
                    group = clients.scheduler.get_schedule_group(Name=props["Name"])
                    if group["Arn"] != props["Arn"]:
                        raise ValidationError(f"Restored schedule group changed for {logical_id}")
                elif resource["Type"] == "AWS::Scheduler::Schedule":
                    schedule = clients.scheduler.get_schedule(
                        Name=props["Name"], GroupName=props.get("GroupName") or "default"
                    )
                    if (
                        schedule["Arn"] != props["Arn"]
                        or schedule["Target"]["Arn"] != props["Target"]["Arn"]
                    ):
                        raise ValidationError(
                            f"Restored schedule reference changed for {logical_id}"
                        )
                elif resource["Type"] == "AWS::SQS::Queue":
                    url = clients.sqs.get_queue_url(QueueName=props["QueueName"])["QueueUrl"]
                    if url != props["QueueUrl"]:
                        raise ValidationError(f"Restored queue reference changed for {logical_id}")
            except (ClientError, KeyError):
                raise ValidationError(
                    f"Cannot verify restored resource {logical_id}. Check the backing service and restore a consistent backup."
                ) from None
