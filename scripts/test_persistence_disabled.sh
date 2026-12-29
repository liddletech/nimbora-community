#!/usr/bin/env bash
# Reuse a disposable volume across two offline containers with persistence off.
set -euo pipefail
image=${LOCALSTACK_IMAGE:-nimbora-community:4.21.0-alpha.12}
volume=$(docker volume create)
container=
cleanup() {
    if [[ -n $container ]]; then docker rm -f "$container" >/dev/null || true; fi
    docker volume rm "$volume" >/dev/null
}
trap cleanup EXIT

for phase in create recreate; do
    container=$(docker run --pull never --network none -d -v "$volume:/var/lib/localstack" \
        -e PERSISTENCE=0 -e SERVICES=scheduler,cloudwatch,ec2,kinesis,firehose,route53resolver,acm,dynamodb,dynamodbstreams,config,ecr,servicediscovery,appconfig,appconfigdata,service-quotas "$image")
    docker exec -i "$container" /opt/code/localstack/.venv/bin/python - "$phase" <<'PY'
import json
import sys
import time
from urllib.request import Request, urlopen
from uuid import NAMESPACE_DNS, uuid4, uuid5

import boto3

endpoint = "http://localhost:4566"
for _ in range(90):
    try:
        with urlopen(endpoint + "/_localstack/persistence", timeout=2) as response:
            assert not json.load(response)["enabled"]
        break
    except OSError:
        time.sleep(1)
else:
    raise RuntimeError("Gateway did not become ready")

session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
region = next(r for r in session.get_available_regions("kinesis") if r.startswith("eu-"))
scheduler, cloudwatch, ec2, kinesis, firehose, resolver, acm, ddb, streams, config, ecr, discovery, appconfig = [
    session.client(service, region_name=region, endpoint_url=endpoint)
    for service in ("scheduler", "cloudwatch", "ec2", "kinesis", "firehose", "route53resolver", "acm", "dynamodb", "dynamodbstreams", "config", "ecr", "servicediscovery", "appconfig")
]
account = str(uuid5(NAMESPACE_DNS, "quota.example.test").int)[:12]
quotas = boto3.client("service-quotas", aws_access_key_id=account, aws_secret_access_key="test", region_name=region, endpoint_url=endpoint)
name = "transient-check"
cidr = "10.82.0.0/16"
creating = sys.argv[1] == "create"
if creating:
    url = f"{endpoint}/_localstack/service-quotas/{account}/{region}/vpc/L-F678F1CE"
    with urlopen(Request(url, data=json.dumps({"Value":12}).encode(), method="PUT", headers={"Content-Type":"application/json"}), timeout=10) as response:
        assert json.load(response)["Quota"]["Value"] == 12
    appconfig.create_application(Name=name)
    discovery.create_http_namespace(Name=name)
    ecr.create_repository(repositoryName=name)
    config.put_config_rule(ConfigRule={"ConfigRuleName": name, "Source": {
        "Owner": "AWS", "SourceIdentifier": "S3_BUCKET_VERSIONING_ENABLED"}})
    ddb.create_table(TableName=name, BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
        StreamSpecification={"StreamEnabled": True, "StreamViewType": "KEYS_ONLY"})
    scheduler.create_schedule_group(Name=name)
    cloudwatch.put_metric_alarm(
        AlarmName=name, Namespace="Recovery", MetricName="Writes", Statistic="Sum",
        Period=60, EvaluationPeriods=1, Threshold=1, ComparisonOperator="GreaterThanThreshold",
    )
    ec2.create_vpc(CidrBlock=cidr)
    resolver.create_firewall_rule_group(Name=name, CreatorRequestId=str(uuid4()))
    acm.request_certificate(DomainName="memory.example.test")
    firehose.create_delivery_stream(DeliveryStreamName=name, S3DestinationConfiguration={
        "BucketARN": "arn:aws:s3:::temporary-bucket",
        "RoleARN": f"arn:aws:iam::{str(uuid4().int)[:12]}:role/firehose",
    })
    kinesis.create_stream(StreamName=name, ShardCount=1)
    kinesis.get_waiter("stream_exists").wait(
        StreamName=name, WaiterConfig={"Delay": 1, "MaxAttempts": 30}
    )

observed = {
    "service-quotas": quotas.get_service_quota(ServiceCode="vpc", QuotaCode="L-F678F1CE")["Quota"]["Value"] == 12,
    "appconfig": bool(appconfig.list_applications()["Items"]),
    "servicediscovery": bool(discovery.list_namespaces()["Namespaces"]),
    "ecr": bool(ecr.describe_repositories()["repositories"]),
    "config": bool(config.describe_config_rules()["ConfigRules"]),
    "dynamodbstreams": bool(streams.list_streams(TableName=name)["Streams"]),
    "scheduler": name in {g["Name"] for g in scheduler.list_schedule_groups()["ScheduleGroups"]},
    "cloudwatch": bool(cloudwatch.describe_alarms(AlarmNames=[name])["MetricAlarms"]),
    "ec2": cidr in {v["CidrBlock"] for v in ec2.describe_vpcs()["Vpcs"]},
    "kinesis": name in kinesis.list_streams()["StreamNames"],
    "firehose": name in firehose.list_delivery_streams()["DeliveryStreamNames"],
    "route53resolver": name in {g["Name"] for g in resolver.list_firewall_rule_groups()["FirewallRuleGroups"]},
    "acm": bool(acm.list_certificates()["CertificateSummaryList"]),
}
assert all(value == creating for value in observed.values()), observed
print("PASS persistence disabled", sys.argv[1], observed)
PY
    docker stop "$container" >/dev/null
    docker rm "$container" >/dev/null
    container=
done
