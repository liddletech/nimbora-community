"""Check regional Service Quotas overrides inside a disposable container."""

import json
import sys
from urllib.request import Request, urlopen
from uuid import NAMESPACE_DNS, uuid5

import boto3

phase = sys.argv[1]
account = str(uuid5(NAMESPACE_DNS, "quotas.example.test").int)[:12]
session = boto3.Session(aws_access_key_id=account, aws_secret_access_key="test")
regions = [r for r in session.get_available_regions("service-quotas") if r.startswith("eu-")]
region = regions[0]
endpoint = "http://localhost:4566"
client = session.client("service-quotas", region_name=region, endpoint_url=endpoint)
params = {"ServiceCode": "vpc", "QuotaCode": "L-F678F1CE"}
url = f"{endpoint}/_localstack/service-quotas/{account}/{region}/vpc/L-F678F1CE"


def override(value):
    body = json.dumps({"Value": value}).encode() if value is not None else None
    request = Request(
        url,
        data=body,
        method="PUT" if body else "DELETE",
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=10) as response:
        return json.load(response)["Quota"]["Value"]


if phase == "upgrade":
    assert override(12) == 12

default = client.get_aws_default_service_quota(**params)["Quota"]
assert default["Value"] == 5
assert default["QuotaArn"].endswith(f":{region}::vpc/L-F678F1CE")
expected = {"restart": 14, "deleted": 5}.get(phase, 12)
applied = client.get_service_quota(**params)["Quota"]
assert applied["Value"] == expected, applied
assert applied["QuotaArn"].endswith(f":{region}:{account}:vpc/L-F678F1CE")
services = [
    s["ServiceCode"]
    for page in client.get_paginator("list_services").paginate(PaginationConfig={"PageSize": 1})
    for s in page["Services"]
]
assert sorted(services) == ["ec2", "lambda", "vpc"]
for operation, value in (("list_aws_default_service_quotas", 5), ("list_service_quotas", expected)):
    pages = client.get_paginator(operation).paginate(
        ServiceCode="vpc", PaginationConfig={"PageSize": 4}
    )
    quotas = [q for page in pages for q in page["Quotas"]]
    assert len(quotas) == len({q["QuotaCode"] for q in quotas}) > 4
    assert [q["Value"] for q in quotas if q["QuotaCode"] == params["QuotaCode"]] == [value]

tenant = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
for owner, r in ((session, regions[1]), (tenant, region)):
    other = owner.client("service-quotas", region_name=r, endpoint_url=endpoint)
    assert other.get_service_quota(**params)["Quota"]["Value"] == 5

if phase == "recover":
    assert override(14) == 14
if phase == "restart":
    assert override(None) == 5
    assert client.get_service_quota(**params)["Quota"]["Value"] == 5
print("PASS Service Quotas defaults, overrides, pagination and isolation", phase)
