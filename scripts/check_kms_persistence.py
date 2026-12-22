"""Exercise KMS ciphertext across rotation, restore and container replacement."""

import base64
import json
import sys

import boto3

phase = sys.argv[1]
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
region = next(r for r in session.get_available_regions("s3") if r.startswith("eu-"))
kms, ssm, secrets = [
    session.client(name, region_name=region, endpoint_url="http://localhost:4566")
    for name in ("kms", "ssm", "secretsmanager")
]
alias = "alias/persistence-test"
name = "kms-persistence-test"
context = {"purpose": name}
tags = [{"TagKey": "purpose", "TagValue": name}]
if phase == "upgrade":
    key = kms.create_key(Description=name, Tags=tags)["KeyMetadata"]
    arn = key["Arn"]
    kms.create_alias(AliasName=alias, TargetKeyId=key["KeyId"])
    policy = json.loads(kms.get_key_policy(KeyId=arn, PolicyName="default")["Policy"])
    policy["Id"] = name
    kms.put_key_policy(KeyId=arn, PolicyName="default", Policy=json.dumps(policy))
    kms.enable_key_rotation(KeyId=arn, RotationPeriodInDays=120)
    old = kms.encrypt(KeyId=alias, Plaintext=b"before", EncryptionContext=context)
    kms.rotate_key_on_demand(KeyId=arn)
    new = kms.encrypt(KeyId=alias, Plaintext=b"after", EncryptionContext=context)
    ssm.put_parameter(
        Name=name,
        Type="SecureString",
        KeyId=arn,
        Value=base64.b64encode(old["CiphertextBlob"]).decode(),
    )
    secrets.create_secret(Name=name, KmsKeyId=arn, SecretBinary=new["CiphertextBlob"])

arn = secrets.describe_secret(SecretId=name)["KmsKeyId"]
assert ssm.get_parameter_history(Name=name)["Parameters"][0]["KeyId"] == arn
if phase == "deleted":
    assert alias not in {a["AliasName"] for a in kms.list_aliases()["Aliases"]}
    assert kms.describe_key(KeyId=arn)["KeyMetadata"]["KeyState"] == "PendingDeletion"
    print("PASS KMS alias removal and pending deletion")
    sys.exit()

key = kms.describe_key(KeyId=alias)["KeyMetadata"]
assert key["Arn"] == arn and key["Description"] == name
if phase == "restart":
    assert key["KeyState"] == "Disabled"
    kms.enable_key(KeyId=arn)
rotation = kms.get_key_rotation_status(KeyId=arn)
assert rotation["KeyRotationEnabled"] and rotation["RotationPeriodInDays"] == 120
assert kms.list_resource_tags(KeyId=arn)["Tags"] == tags
assert json.loads(kms.get_key_policy(KeyId=arn, PolicyName="default")["Policy"])["Id"] == name
before = ssm.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]
after = secrets.get_secret_value(SecretId=name)["SecretBinary"]
for blob, expected in [(base64.b64decode(before), b"before"), (after, b"after")]:
    result = kms.decrypt(CiphertextBlob=blob, EncryptionContext=context)
    assert result["Plaintext"] == expected and result["KeyId"] == arn
if phase == "recover":
    kms.disable_key(KeyId=arn)
elif phase == "restart":
    kms.delete_alias(AliasName=alias)
    kms.schedule_key_deletion(KeyId=arn, PendingWindowInDays=7)
print("PASS KMS rotation and ciphertext", phase)
