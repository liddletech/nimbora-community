"""Verify restored KMS dependencies and isolated resources on the offline gateway."""

import json
import sys
from uuid import NAMESPACE_DNS, uuid5

import boto3
from botocore.exceptions import ClientError

phase = sys.argv[1]
endpoint = "http://localhost:4566"
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
regions = [r for r in session.get_available_regions("s3") if r.startswith("eu-")]
region = regions[0]
cfn, kms, ssm = [
    session.client(name, region_name=region, endpoint_url=endpoint)
    for name in ("cloudformation", "kms", "ssm")
]
stack = "dependency-check"
alias = "alias/stack-dependency"
parameter = "/dependency/arn"
template = {
    "Resources": {
        "Encryption": {"Type": "AWS::KMS::Key", "Properties": {"Description": stack}},
        "KeyAlias": {
            "Type": "AWS::KMS::Alias",
            "Properties": {"AliasName": alias, "TargetKeyId": {"Ref": "Encryption"}},
        },
    },
    "Outputs": {"Key": {"Value": {"Ref": "Encryption"}}},
}


def wait(operation: str) -> None:
    cfn.get_waiter(f"stack_{operation}_complete").wait(
        StackName=stack, WaiterConfig={"Delay": 1, "MaxAttempts": 60}
    )


if phase == "upgrade":
    cfn.create_stack(StackName=stack, TemplateBody=json.dumps(template))
    wait("create")
    arn = kms.describe_key(KeyId=alias)["KeyMetadata"]["Arn"]
    ssm.put_parameter(Name=parameter, Type="String", Value=arn)

arn = ssm.get_parameter(Name=parameter)["Parameter"]["Value"]
key_id = arn.split("/")[-1]
if phase == "deleted":
    assert alias not in {a["AliasName"] for a in kms.list_aliases()["Aliases"]}
    assert kms.describe_key(KeyId=arn)["KeyMetadata"]["KeyState"] == "PendingDeletion"
else:
    assert kms.describe_key(KeyId=alias)["KeyMetadata"]["Arn"] == arn
    assert cfn.describe_stacks(StackName=stack)["Stacks"][0]["Outputs"][0]["OutputValue"] == key_id

# The same names in a second account and another region must resolve independently.
account = str(uuid5(NAMESPACE_DNS, "tenant.example.test").int)[:12]
tenant = boto3.Session(aws_access_key_id=account, aws_secret_access_key="test")
seen = {arn}
for owner, location in [(tenant, region), (session, regions[1])]:
    keys, parameters, email = [
        owner.client(service, region_name=location, endpoint_url=endpoint)
        for service in ("kms", "ssm", "ses")
    ]
    if phase == "upgrade":
        local_key = keys.create_key()["KeyMetadata"]
        keys.create_alias(AliasName=alias, TargetKeyId=local_key["KeyId"])
        parameters.put_parameter(Name=parameter, Type="String", Value=local_key["Arn"])
        email.create_template(
            Template={"TemplateName": stack, "SubjectPart": local_key["Arn"], "TextPart": "test"}
        )
    local_arn = keys.describe_key(KeyId=alias)["KeyMetadata"]["Arn"]
    assert local_arn not in seen
    seen.add(local_arn)
    assert local_arn.split(":")[3] == location
    assert local_arn.split(":")[4] == (account if owner is tenant else arn.split(":")[4])
    assert parameters.get_parameter(Name=parameter)["Parameter"]["Value"] == local_arn
    assert (
        local_arn
        in email.test_render_template(TemplateName=stack, TemplateData="{}")["RenderedTemplate"]
    )

if phase == "restart":
    replacement = kms.create_key()["KeyMetadata"]["KeyId"]
    kms.update_alias(AliasName=alias, TargetKeyId=replacement)
    try:
        cfn.delete_stack(StackName=stack)
    except ClientError as exc:
        assert "Restored alias target changed for KeyAlias" in str(exc), exc
    else:
        raise AssertionError("CloudFormation accepted a retargeted alias")
    assert kms.describe_key(KeyId=arn)["KeyMetadata"]["KeyState"] == "Enabled"
    kms.update_alias(AliasName=alias, TargetKeyId=key_id)
    cfn.delete_stack(StackName=stack)
    wait("delete")
print("PASS stack key dependencies and account/region isolation", phase)
