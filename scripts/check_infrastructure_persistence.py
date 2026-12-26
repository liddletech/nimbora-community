"""Exercise a stack spanning the four services added in 4.20.0."""

import json
import sys

import boto3

phase = sys.argv[1]
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
region = next(r for r in session.get_available_regions("s3") if r.startswith("eu-"))
cfn, ec2, scheduler, cw, kinesis, ssm = [
    session.client(service, region_name=region, endpoint_url="http://localhost:4566")
    for service in ("cloudformation", "ec2", "scheduler", "cloudwatch", "kinesis", "ssm")
]
name = "infrastructure-recovery"
parameter = "/infrastructure/mode"
checkpoint = "/checks/infrastructure"
template = {
    "Parameters": {"Mode": {"Type": "String", "Default": "initial"}},
    "Resources": {
        "Network": {"Type": "AWS::EC2::VPC", "Properties": {"CidrBlock": "10.81.0.0/16"}},
        "Routes": {"Type": "AWS::EC2::RouteTable", "Properties": {"VpcId": {"Ref": "Network"}}},
        "Group": {"Type": "AWS::Scheduler::ScheduleGroup", "Properties": {"Name": name}},
        "Stream": {
            "Type": "AWS::Kinesis::Stream",
            "Properties": {
                "Name": name,
                "ShardCount": 1,
                "StreamModeDetails": {"StreamMode": "PROVISIONED"},
            },
        },
        "Alarm": {
            "Type": "AWS::CloudWatch::Alarm",
            "Properties": {
                "AlarmName": name,
                "Namespace": "AWS/Kinesis",
                "MetricName": "IncomingRecords",
                "Dimensions": [{"Name": "StreamName", "Value": {"Ref": "Stream"}}],
                "ActionsEnabled": False,
                "EvaluationPeriods": 1,
                "Threshold": 10,
                "Statistic": "Sum",
                "ComparisonOperator": "GreaterThanThreshold",
                "Period": 60,
            },
        },
        "ModeValue": {
            "Type": "AWS::SSM::Parameter",
            "Properties": {"Name": parameter, "Type": "String", "Value": {"Ref": "Mode"}},
        },
    },
}


def wait(operation: str) -> None:
    cfn.get_waiter(f"stack_{operation}_complete").wait(
        StackName=name, WaiterConfig={"Delay": 1, "MaxAttempts": 60}
    )


def identity() -> dict:
    resources = cfn.list_stack_resources(StackName=name)["StackResourceSummaries"]
    ids = {r["LogicalResourceId"]: r["PhysicalResourceId"] for r in resources}
    assert ids.keys() == template["Resources"].keys(), ids
    return {
        "stack": cfn.describe_stacks(StackName=name)["Stacks"][0]["StackId"],
        "ids": ids,
        "group": scheduler.get_schedule_group(Name=name)["Arn"],
        "stream": kinesis.describe_stream_summary(StreamName=name)["StreamDescriptionSummary"][
            "StreamARN"
        ],
    }


def verify(saved: dict, mode: str) -> None:
    assert identity() == saved["identity"]
    ids = saved["identity"]["ids"]
    (table,) = ec2.describe_route_tables(RouteTableIds=[ids["Routes"]])["RouteTables"]
    assert table["VpcId"] == ids["Network"]
    (alarm,) = cw.describe_alarms(AlarmNames=[name])["MetricAlarms"]
    assert not alarm["ActionsEnabled"] and alarm["Dimensions"] == [
        {"Name": "StreamName", "Value": name}
    ], alarm
    assert ssm.get_parameter(Name=parameter)["Parameter"]["Value"] == mode
    iterator = kinesis.get_shard_iterator(
        StreamName=name, ShardId=saved["shard"], ShardIteratorType="TRIM_HORIZON"
    )["ShardIterator"]
    (record,) = kinesis.get_records(ShardIterator=iterator)["Records"]
    assert record["SequenceNumber"] == saved["sequence"] and record["Data"] == b"before-update"


if phase == "upgrade":
    cfn.create_stack(StackName=name, TemplateBody=json.dumps(template))
    wait("create")
    receipt = kinesis.put_record(StreamName=name, Data=b"before-update", PartitionKey="stack")
    saved = {
        "identity": identity(),
        "sequence": receipt["SequenceNumber"],
        "shard": receipt["ShardId"],
    }
    ssm.put_parameter(Name=checkpoint, Type="String", Value=json.dumps(saved))
    verify(saved, "initial")
else:
    saved = json.loads(ssm.get_parameter(Name=checkpoint)["Parameter"]["Value"])
    if phase == "recover":
        verify(saved, "initial")
        cfn.update_stack(
            StackName=name,
            TemplateBody=json.dumps(template),
            Parameters=[{"ParameterKey": "Mode", "ParameterValue": "updated"}],
        )
        wait("update")
        verify(saved, "updated")
    elif phase == "restart":
        verify(saved, "updated")
        cfn.delete_stack(StackName=name)
        wait("delete")
    elif phase == "deleted":
        ids = saved["identity"]["ids"]
        assert ids["Network"] not in {v["VpcId"] for v in ec2.describe_vpcs()["Vpcs"]}
        assert ids["Routes"] not in {
            t["RouteTableId"] for t in ec2.describe_route_tables()["RouteTables"]
        }
        assert name not in {g["Name"] for g in scheduler.list_schedule_groups()["ScheduleGroups"]}
        assert name not in kinesis.list_streams()["StreamNames"]
        assert not cw.describe_alarms(AlarmNames=[name])["MetricAlarms"]
        assert ssm.get_parameters(Names=[parameter])["InvalidParameters"] == [parameter]
    else:
        raise ValueError(phase)
print("PASS restored infrastructure stack", phase)
