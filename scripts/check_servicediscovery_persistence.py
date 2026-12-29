"""Exercise Cloud Map discovery against the isolated container gateway."""

import sys
from uuid import NAMESPACE_DNS, uuid5

import boto3
from botocore.config import Config

phase = sys.argv[1]
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
regions = [r for r in session.get_available_regions("servicediscovery") if r.startswith("eu-")]
endpoint = "http://localhost:4566"
client = session.client(
    "servicediscovery",
    region_name=regions[0],
    endpoint_url=endpoint,
    config=Config(inject_host_prefix=False),
)
query = {"NamespaceName": "apps", "ServiceName": "api"}
tags = [{"Key": "team", "Value": "demo"}]


def completed(response):
    operation = client.get_operation(OperationId=response["OperationId"])["Operation"]
    assert operation["Status"] == "SUCCESS", operation
    return operation["Targets"]


if phase == "upgrade":
    ns = completed(client.create_http_namespace(Name="apps", Tags=tags))["NAMESPACE"]
    service = client.create_service(
        Name="api", NamespaceId=ns, HealthCheckCustomConfig={"FailureThreshold": 1}
    )["Service"]
    client.tag_resource(ResourceARN=service["Arn"], Tags=tags)
    completed(
        client.register_instance(
            ServiceId=service["Id"], InstanceId="one", Attributes={"stage": "qa"}
        )
    )
    client.update_instance_custom_health_status(
        ServiceId=service["Id"], InstanceId="one", Status="UNHEALTHY"
    )

tenant = boto3.Session(
    aws_access_key_id=str(uuid5(NAMESPACE_DNS, "tenant.example.test").int)[:12],
    aws_secret_access_key="test",
)
for owner, region in ((session, regions[1]), (tenant, regions[0])):
    other = owner.client("servicediscovery", region_name=region, endpoint_url=endpoint)
    assert not other.list_namespaces()["Namespaces"] and not other.list_services()["Services"]

if phase == "deleted":
    assert not client.list_namespaces()["Namespaces"] and not client.list_services()["Services"]
else:
    (namespace,) = client.list_namespaces()["Namespaces"]
    ns = namespace["Id"]
    (service,) = client.list_services(Filters=[{"Name": "NAMESPACE_ID", "Values": [ns]}])[
        "Services"
    ]
    sid = service["Id"]
    assert client.get_service(Id=sid)["Service"]["NamespaceId"] == ns
    assert client.get_namespace(Id=ns)["Namespace"]["ServiceCount"] == 1
    assert client.list_tags_for_resource(ResourceARN=namespace["Arn"])["Tags"] == tags
    assert client.list_tags_for_resource(ResourceARN=service["Arn"])["Tags"] == tags
    args = {"ServiceId": sid, "InstanceId": "one"}
    status = "HEALTHY" if phase == "restart" else "UNHEALTHY"
    stage = "prod" if phase == "restart" else "qa"
    assert client.get_instances_health_status(ServiceId=sid)["Status"] == {"one": status}
    assert client.get_instance(**args)["Instance"]["Attributes"] == {"stage": stage}
    result = client.discover_instances(
        **query, QueryParameters={"stage": stage}, HealthStatus=status
    )
    (instance,) = result["Instances"]
    assert instance["InstanceId"] == "one" and instance["HealthStatus"] == status
    assert (
        result["InstancesRevision"]
        == client.discover_instances_revision(**query)["InstancesRevision"]
    )
    assert not client.discover_instances(
        **query, QueryParameters={"stage": "missing"}, HealthStatus="ALL"
    )["Instances"]
    if phase == "recover":
        completed(client.register_instance(**args, Attributes={"stage": "prod"}))
        client.update_instance_custom_health_status(**args, Status="HEALTHY")
        completed(client.update_service(Id=sid, Service={"Description": "updated"}))
    if phase == "restart":
        assert service["Description"] == "updated" and service["InstanceCount"] == 1
        completed(client.deregister_instance(**args))
        assert not client.discover_instances(**query, HealthStatus="ALL")["Instances"]
        client.delete_service(Id=sid)
        completed(client.delete_namespace(Id=ns))
print("PASS Cloud Map HTTP discovery, custom health, tags and isolation", phase)
