"""Check AWS Config recorder state, delivery settings and rule identity offline."""

import json
import sys
from uuid import NAMESPACE_DNS, uuid5

import boto3

phase = sys.argv[1]
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
regions = [r for r in session.get_available_regions("config") if r.startswith("eu-")]
endpoint = "http://localhost:4566"
client = session.client("config", region_name=regions[0], endpoint_url=endpoint)
ssm = session.client("ssm", region_name=regions[0], endpoint_url=endpoint)
parameter = "/checks/config"
name = "audit"
rule = {
    "ConfigRuleName": "versioning",
    "Source": {"Owner": "AWS", "SourceIdentifier": "S3_BUCKET_VERSIONING_ENABLED"},
    "Scope": {"ComplianceResourceTypes": ["AWS::S3::Bucket"]},
}


def empty(other):
    assert not other.describe_configuration_recorders()["ConfigurationRecorders"]
    assert not other.describe_configuration_recorder_status()["ConfigurationRecordersStatus"]
    assert not other.describe_delivery_channels()["DeliveryChannels"]
    assert not other.describe_config_rules()["ConfigRules"]


def configure(stage):
    role = str(uuid5(NAMESPACE_DNS, "config.example.test").int)[:12]
    client.put_configuration_recorder(
        ConfigurationRecorder={
            "name": name,
            "roleARN": f"arn:aws:iam::{role}:role/{stage}",
            "recordingGroup": {"allSupported": True},
        }
    )
    client.put_delivery_channel(
        DeliveryChannel={
            "name": name,
            "s3BucketName": "config-audit",
            "s3KeyPrefix": stage,
            "configSnapshotDeliveryProperties": {"deliveryFrequency": "Six_Hours"},
        }
    )
    client.put_config_rule(
        ConfigRule={**rule, "Description": stage}, Tags=[{"Key": "stage", "Value": stage}]
    )


if phase == "upgrade":
    configure("initial")
    client.start_configuration_recorder(ConfigurationRecorderName=name)

tenant = boto3.Session(
    aws_access_key_id=str(uuid5(NAMESPACE_DNS, "tenant.example.test").int)[:12],
    aws_secret_access_key="test",
)
for owner, region in ((session, regions[1]), (tenant, regions[0])):
    empty(owner.client("config", region_name=region, endpoint_url=endpoint))

if phase == "deleted":
    empty(client)
else:
    stage = "updated" if phase == "restart" else "initial"
    (recorder,) = client.describe_configuration_recorders()["ConfigurationRecorders"]
    (status,) = client.describe_configuration_recorder_status()["ConfigurationRecordersStatus"]
    (channel,) = client.describe_delivery_channels()["DeliveryChannels"]
    (restored,) = client.describe_config_rules()["ConfigRules"]
    assert recorder["name"] == name and recorder["roleARN"].endswith("/" + stage)
    assert status["recording"] == (phase != "restart"), status
    assert channel["s3KeyPrefix"] == stage
    assert channel["configSnapshotDeliveryProperties"]["deliveryFrequency"] == "Six_Hours"
    assert restored["Description"] == stage and restored["Scope"] == rule["Scope"]
    arn = restored["ConfigRuleArn"]
    assert client.list_tags_for_resource(ResourceArn=arn)["Tags"] == [
        {"Key": "stage", "Value": stage}
    ]
    identity = [arn, restored["ConfigRuleId"], status["lastStartTime"].isoformat()]
    if phase == "upgrade":
        ssm.put_parameter(Name=parameter, Type="String", Value=json.dumps(identity))
    else:
        assert identity == json.loads(ssm.get_parameter(Name=parameter)["Parameter"]["Value"])
    if phase == "recover":
        client.stop_configuration_recorder(ConfigurationRecorderName=name)
        configure("updated")
    if phase == "restart":
        assert status["lastStopTime"] >= status["lastStartTime"]
        client.delete_config_rule(ConfigRuleName=rule["ConfigRuleName"])
        client.delete_delivery_channel(DeliveryChannelName=name)
        client.delete_configuration_recorder(ConfigurationRecorderName=name)
print("PASS AWS Config recorder, channel, rule identity and isolation", phase)
