"""Exercise local private ECR repositories across container replacement."""

import json
import sys
from uuid import NAMESPACE_DNS, uuid5

import boto3

phase = sys.argv[1]
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
regions = [r for r in session.get_available_regions("ecr") if r.startswith("eu-")]
endpoint = "http://localhost:4566"
client = session.client("ecr", region_name=regions[0], endpoint_url=endpoint)
cfn = session.client("cloudformation", region_name=regions[0], endpoint_url=endpoint)
stack = "registry-check"
name = "demo"
manifest = json.dumps(
    {"mediaType": "application/vnd.oci.image.manifest.v1+json", "schemaVersion": 2, "layers": []}
)
policy = {
    "Version": "2012-10-17",
    "Statement": [{"Effect": "Allow", "Principal": "*", "Action": "ecr:BatchGetImage"}],
}
lifecycle = {
    "rules": [
        {
            "rulePriority": 1,
            "selection": {"tagStatus": "any", "countType": "imageCountMoreThan", "countNumber": 3},
            "action": {"type": "expire"},
        }
    ]
}
if phase == "upgrade":
    cfn.create_stack(
        StackName=stack,
        TemplateBody=json.dumps(
            {
                "Resources": {
                    "Repo": {"Type": "AWS::ECR::Repository", "Properties": {"RepositoryName": name}}
                },
                "Outputs": {
                    "Name": {"Value": {"Ref": "Repo"}},
                    "Arn": {"Value": {"Fn::GetAtt": ["Repo", "Arn"]}},
                    "Uri": {"Value": {"Fn::GetAtt": ["Repo", "RepositoryUri"]}},
                },
            }
        ),
    )
    cfn.get_waiter("stack_create_complete").wait(
        StackName=stack, WaiterConfig={"Delay": 1, "MaxAttempts": 30}
    )
    client.set_repository_policy(repositoryName=name, policyText=json.dumps(policy))
    client.put_lifecycle_policy(repositoryName=name, lifecyclePolicyText=json.dumps(lifecycle))
    client.put_image(repositoryName=name, imageManifest=manifest, imageTag="first")

tenant = boto3.Session(
    aws_access_key_id=str(uuid5(NAMESPACE_DNS, "tenant.example.test").int)[:12],
    aws_secret_access_key="test",
)
for owner, region in ((session, regions[1]), (tenant, regions[0])):
    assert not owner.client(
        "ecr", region_name=region, endpoint_url=endpoint
    ).describe_repositories()["repositories"]
if phase == "deleted":
    assert not client.describe_repositories()["repositories"]
else:
    (repo,) = client.describe_repositories(repositoryNames=[name])["repositories"]
    arn = repo["repositoryArn"]
    outputs = cfn.describe_stacks(StackName=stack)["Stacks"][0]["Outputs"]
    assert {o["OutputKey"]: o["OutputValue"] for o in outputs} == {
        "Name": name,
        "Arn": arn,
        "Uri": repo["repositoryUri"],
    }
    assert json.loads(client.get_repository_policy(repositoryName=name)["policyText"]) == policy
    assert (
        json.loads(client.get_lifecycle_policy(repositoryName=name)["lifecyclePolicyText"])
        == lifecycle
    )
    tag = "second" if phase == "restart" else "first"
    (image,) = client.batch_get_image(repositoryName=name, imageIds=[{"imageTag": tag}])["images"]
    assert json.loads(image["imageManifest"]) == json.loads(manifest)
    if phase == "upgrade":
        client.tag_resource(
            resourceArn=arn, tags=[{"Key": "digest", "Value": image["imageId"]["imageDigest"]}]
        )
    assert client.list_tags_for_resource(resourceArn=arn)["tags"] == [
        {"Key": "digest", "Value": image["imageId"]["imageDigest"]}
    ]
    if phase == "recover":
        client.put_image(repositoryName=name, imageManifest=manifest, imageTag="second")
        client.batch_delete_image(repositoryName=name, imageIds=[{"imageTag": "first"}])
    if phase == "restart":
        assert [i["imageTag"] for i in client.list_images(repositoryName=name)["imageIds"]] == [
            "second"
        ]
        client.batch_delete_image(repositoryName=name, imageIds=[{"imageTag": "second"}])
        cfn.delete_stack(StackName=stack)
        cfn.get_waiter("stack_delete_complete").wait(
            StackName=stack, WaiterConfig={"Delay": 1, "MaxAttempts": 30}
        )
print("PASS ECR repository, CloudFormation references, policies, tags and manifests", phase)
