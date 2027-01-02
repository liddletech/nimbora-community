#!/usr/bin/env bash
# Exercise the local image without publishing ports or mounting existing state.
set -euo pipefail
image=${LOCALSTACK_IMAGE:-nimbora-community:4.22.0-alpha.2}
seed=${SEED_IMAGE:-${ALPHA_IMAGE:-$image}}
docker image inspect "$image" "$seed" >/dev/null
container=
original=
restored=
rollback=
cleanup() {
    if [[ -n $container ]]; then docker rm -f "$container" >/dev/null || true; fi
    if [[ -n $original ]]; then docker volume rm "$original" >/dev/null || true; fi
    if [[ -n $rollback ]]; then docker volume rm "$rollback" >/dev/null || true; fi
    if [[ -n $restored ]]; then docker volume rm "$restored" >/dev/null || true; fi
}
trap cleanup EXIT
original=$(docker volume create)
restored=$(docker volume create)
volume=$original
python=/opt/code/localstack/.venv/bin/python

start() {
    container=$(docker run --pull never -d --network none -v "$volume:/var/lib/localstack" \
        -e PERSISTENCE=1 -e SERVICES=ssm,s3,dynamodb,dynamodbstreams,secretsmanager,sqs,sns,iam,lambda,logs,cloudformation,events,stepfunctions,apigateway,kms,route53,ses,scheduler,cloudwatch,ec2,kinesis,firehose,route53resolver,acm,config,ecr,servicediscovery,appconfig,appconfigdata,service-quotas -e ROUTE53_LOCAL_DNS=1 \
        "${@:2}" "$1")
    for ((i=0; i<90; i++)); do
        if docker exec "$container" curl -fsS http://localhost:4566/_localstack/health >/dev/null 2>&1; then
            if [[ $1 == "$image" ]]; then
                # The offline gateway generates a self-signed certificate.
                docker exec "$container" curl -kfsS --max-time 10 \
                    https://localhost:4566/_localstack/health >/dev/null
            fi
            return
        fi
        sleep 1
    done
    docker logs --tail 30 "$container"
    exit 1
}

stop() {
    docker stop "$container" >/dev/null
    docker rm "$container" >/dev/null
    container=
}

offline() {
    docker run --pull never --rm -i --network none --entrypoint "$python" \
        -v "$original:/original" -v "$restored:/restored" "$image" "$@"
}

check_stack() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_stack_persistence.py"
}

check_workflow() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_workflow_persistence.py"
}

check_kms() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_kms_persistence.py"
}

check_dns_email() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_dns_email_persistence.py"
}

check_lambda_mapping() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_lambda_mapping_persistence.py"
}

check_acm() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_acm_persistence.py"
}

check_resolver() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_route53resolver_persistence.py"
}

check_quotas() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_servicequotas_persistence.py"
}

check_appconfig() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_appconfig_persistence.py"
}

check_cloud_map() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_servicediscovery_persistence.py"
}

check_ecr() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_ecr_persistence.py"
}

check_config() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_config_persistence.py"
}

check_dynamodbstreams() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_dynamodbstreams_persistence.py"
}

check_firehose() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_firehose_persistence.py"
}

check_kinesis() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_kinesis_persistence.py"
}

check_ec2() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_ec2_persistence.py"
}

check_cloudwatch() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_cloudwatch_persistence.py"
}

check_scheduler() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_scheduler_persistence.py"
}

check_infrastructure() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_infrastructure_persistence.py"
}

check_stack_key() {
    docker exec -i "$container" "$python" - "$1" <"$(dirname "$0")/check_stack_key_persistence.py"
}

exercise() {
    case "$1" in
        provision|rollback)
            local action=baseline
            if [[ $1 == provision ]]; then action=upgrade; fi
            if (( seed_count >= 10 )); then check_stack "$action"; fi
            if (( seed_count >= 13 )); then check_workflow "$action"; fi
            if (( seed_count >= 14 )); then check_kms "$action"; fi
            if (( seed_count >= 16 )); then check_dns_email "$action"; fi
            if (( seed_count >= 17 )); then check_scheduler "$action"; fi
            if (( seed_count >= 18 )); then check_cloudwatch "$action"; fi
            if (( seed_count >= 19 )); then check_ec2 "$action"; fi
            if (( seed_count >= 20 )); then check_kinesis "$action"; fi
            if (( seed_count >= 21 )); then check_firehose "$action"; fi
            if (( seed_count >= 22 )); then check_resolver "$action"; fi
            if (( seed_count >= 23 )); then check_acm "$action"; fi
            if (( seed_count >= 24 )); then check_dynamodbstreams "$action"; fi
            if (( seed_count >= 25 )); then check_config "$action"; fi
            if (( seed_count >= 26 )); then check_ecr "$action"; fi
            if (( seed_count >= 27 )); then check_cloud_map "$action"; fi
            if (( seed_count >= 28 )); then check_appconfig "$action"; fi
            if (( seed_count >= 29 )); then check_quotas "$action"; fi
            ;;
        upgrade)
            if (( seed_count >= 10 )); then check_stack baseline; else check_stack upgrade; fi
            if (( seed_count >= 13 )); then check_workflow baseline; else check_workflow upgrade; fi
            if (( seed_count >= 14 )); then check_kms baseline; else check_kms upgrade; fi
            if (( seed_count >= 16 )); then check_dns_email baseline; else check_dns_email upgrade; fi
            if (( seed_count >= 17 )); then check_scheduler baseline; else check_scheduler upgrade; fi
            if (( seed_count >= 18 )); then check_cloudwatch baseline; else check_cloudwatch upgrade; fi
            check_cloudwatch advanced
            if (( seed_count >= 19 )); then check_ec2 baseline; else check_ec2 upgrade; fi
            check_ec2 routing
            if (( seed_count >= 20 )); then check_kinesis baseline; else check_kinesis upgrade; fi
            if (( seed_count >= 21 )); then check_firehose baseline; else check_firehose upgrade; fi
            if (( seed_count >= 22 )); then check_resolver baseline; else check_resolver upgrade; fi
            if (( seed_count >= 23 )); then check_acm baseline; else check_acm upgrade; fi
            if (( seed_count >= 24 )); then check_dynamodbstreams baseline; else check_dynamodbstreams upgrade; fi
            if (( seed_count >= 25 )); then check_config baseline; else check_config upgrade; fi
            if (( seed_count >= 26 )); then check_ecr baseline; else check_ecr upgrade; fi
            if (( seed_count >= 27 )); then check_cloud_map baseline; else check_cloud_map upgrade; fi
            if (( seed_count >= 28 )); then check_appconfig baseline; else check_appconfig upgrade; fi
            if (( seed_count >= 29 )); then check_quotas baseline; else check_quotas upgrade; fi
            check_stack_key upgrade
            check_infrastructure upgrade
            ;;
        recover|restart)
            check_stack "$1"
            check_workflow "$1"
            check_kms "$1"
            check_dns_email "$1"
            check_scheduler "$1"
            check_cloudwatch "$1"
            # Disassociate the firewall before the network stack deletes its VPC.
            check_resolver "$1"
            check_acm "$1"
            check_dynamodbstreams "$1"
            check_config "$1"
            check_ecr "$1"
            check_cloud_map "$1"
            check_appconfig "$1"
            check_quotas "$1"
            check_ec2 "$1"
            check_kinesis "$1"
            check_firehose "$1"
            check_stack_key "$1"
            check_infrastructure "$1"
            ;;
    esac
    docker exec -i "$container" "$python" - "$1" "${SEED_ENCRYPTED:-0}" "$image" "${EXPECTED_RUNTIME_VERSION:-}" "$seed_count" <<'PY'
import io
import json
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
import urllib.request
from pathlib import Path

import boto3

phase = sys.argv[1]
seed_count = int(sys.argv[5])
endpoint = "http://localhost:4566"
expected_version = sys.argv[4] or ("4.22.0a2" if sys.argv[3] == "nimbora-community:4.22.0-alpha.2" else "")
if phase == "upgrade" and expected_version:
    with urllib.request.urlopen(endpoint + "/_localstack/health", timeout=5) as response:
        version = json.load(response)["version"]
    if version != expected_version:
        raise RuntimeError(f"Expected {expected_version}, got {version}")
    with urllib.request.urlopen(endpoint + "/_localstack/info", timeout=5) as response:
        info = json.load(response)
    assert info["distribution"] == "Nimbora-Community"
    assert info["upstream_version"] == "4.14.0"
    print("PASS distribution and runtime version", version)
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
region = next(r for r in session.get_available_regions("s3") if r.startswith("eu-"))
ssm, s3, db, secrets, sqs, sns = [
    session.client(name, region_name=region, endpoint_url=endpoint)
    for name in ("ssm", "s3", "dynamodb", "secretsmanager", "sqs", "sns")
]
obj = dict(Bucket="beta-example", Key="sample")
key = {"pk": {"S": "item"}}
if phase == "seed":
    ssm.put_parameter(Name="/demo/key", Value="hello", Type="String")
    s3.create_bucket(Bucket=obj["Bucket"], CreateBucketConfiguration={"LocationConstraint": region})
    s3.put_object(**obj, Body=b"object")
    db.create_table(TableName="Example", BillingMode="PAY_PER_REQUEST",
                    KeySchema=[dict(AttributeName="pk", KeyType="HASH")],
                    AttributeDefinitions=[dict(AttributeName="pk", AttributeType="S")])
    db.put_item(TableName="Example", Item=key)
    secrets.create_secret(Name="demo/example", SecretString="synthetic")
    url = sqs.create_queue(QueueName="events")["QueueUrl"]
    sqs.send_message(QueueUrl=url, MessageBody="message")
    sns.create_topic(Name="updates")
    if sys.argv[2] == "1":
        mirrors = list(Path("/var/lib/localstack/state").rglob("*.json.mirror"))
        assert len(mirrors) == 6
        assert all("encrypted" in json.loads(path.read_bytes()) for path in mirrors)
else:
    assert ssm.get_parameter(Name="/demo/key")["Parameter"]["Value"] == "hello"
    assert s3.get_object(**obj)["Body"].read() == b"object"
    assert db.get_item(TableName="Example", Key=key)["Item"] == key
    assert secrets.get_secret_value(SecretId="demo/example")["SecretString"] == "synthetic"
    url = sqs.get_queue_url(QueueName="events")["QueueUrl"]
    assert sqs.receive_message(QueueUrl=url, VisibilityTimeout=0)["Messages"][0]["Body"] == "message"
    assert sns.list_topics()["Topics"][0]["TopicArn"].endswith(":updates")
    if phase == "rollback" and seed_count == 6:
        print("PASS rollback to original image")
        sys.exit(0)
    create_resources = phase == "provision" or (phase == "upgrade" and seed_count == 6)
    iam = session.client("iam", region_name=region, endpoint_url=endpoint)
    if create_resources:
        iam.create_user(UserName="demo", Tags=[{"Key": "env", "Value": "test"}])
        iam.create_group(GroupName="team")
        iam.add_user_to_group(GroupName="team", UserName="demo")
        trust = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow",
                 "Principal": {"Service": "lambda.amazonaws.com"}, "Action": "sts:AssumeRole"}]}
        iam.create_role(RoleName="worker", AssumeRolePolicyDocument=json.dumps(trust))
        iam.create_instance_profile(InstanceProfileName="profile")
        iam.add_role_to_instance_profile(InstanceProfileName="profile", RoleName="worker")
        document = json.dumps({"Version": "2012-10-17", "Statement": [
            {"Effect": "Allow", "Action": "s3:ListAllMyBuckets", "Resource": "*"}]})
        arn = iam.create_policy(PolicyName="reader", PolicyDocument=document)["Policy"]["Arn"]
        iam.create_policy_version(PolicyArn=arn, PolicyDocument=document, SetAsDefault=True)
        iam.attach_group_policy(GroupName="team", PolicyArn=arn)
        iam.attach_role_policy(RoleName="worker", PolicyArn=arn)
        iam.put_user_policy(UserName="demo", PolicyName="inline", PolicyDocument=document)
        access = iam.create_access_key(UserName="demo")["AccessKey"]
        iam.update_access_key(UserName="demo", AccessKeyId=access["AccessKeyId"], Status="Inactive")
    assert iam.get_group(GroupName="team")["Users"][0]["UserName"] == "demo"
    assert iam.list_user_tags(UserName="demo")["Tags"][0]["Value"] == "test"
    assert iam.list_user_policies(UserName="demo")["PolicyNames"] == ["inline"]
    profile = iam.get_instance_profile(InstanceProfileName="profile")["InstanceProfile"]
    assert profile["Roles"][0]["RoleId"] == iam.get_role(RoleName="worker")["Role"]["RoleId"]
    arn = iam.list_attached_role_policies(RoleName="worker")["AttachedPolicies"][0]["PolicyArn"]
    policy = iam.get_policy(PolicyArn=arn)["Policy"]
    assert policy["DefaultVersionId"] == "v2" and policy["AttachmentCount"] == 2
    assert iam.list_access_keys(UserName="demo")["AccessKeyMetadata"][0]["Status"] == "Inactive"
    functions = session.client("lambda", region_name=region, endpoint_url=endpoint)
    role = iam.get_role(RoleName="worker")["Role"]["Arn"]
    if create_resources:
        package = io.BytesIO()
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr("index.py", "def handler(event, context): return event")
        functions.create_function(
            FunctionName="demo", Runtime="python3.12", Role=role, Handler="index.handler",
            Environment={"Variables": {"MODE": "demo"}}, Tags={"env": "test"},
            Code={"ZipFile": package.getvalue()},
        )
    restored = functions.get_function(FunctionName="demo")
    assert restored["Configuration"]["Role"] == role
    assert restored["Configuration"]["Environment"]["Variables"] == {"MODE": "demo"}
    assert restored["Tags"] == {"env": "test"}
    # The isolated runner has no Docker socket. Check the deployment package directly.
    from urllib.parse import urlsplit
    location = urlsplit(restored["Code"]["Location"])
    with urllib.request.urlopen(endpoint + location.path + "?" + location.query, timeout=10) as response:
        with zipfile.ZipFile(io.BytesIO(response.read())) as archive:
            assert archive.read("index.py") == b"def handler(event, context): return event"
    with urllib.request.urlopen(endpoint + "/_localstack/persistence") as response:
        status = json.load(response)
    if phase in ("provision", "rollback"):
        mirrors = list(Path("/var/lib/localstack/state").rglob("*.json.mirror"))
        assert len(mirrors) == seed_count + 1, mirrors
        assert all("encrypted" in json.loads(path.read_bytes()) for path in mirrors)
        print("PASS", phase, seed_count, "encrypted services")
        sys.exit(0)
    print("Snapshot totals", status["snapshots"])
    services = status["services"]
    seeded = {"ssm", "dynamodb", "s3", "secretsmanager", "sns", "sqs"}
    expected = seeded | {"iam", "lambda", "logs", "cloudformation", "events", "stepfunctions", "apigateway"}
    if seed_count >= 10:
        seeded.update({"iam", "lambda", "logs", "cloudformation"})
    if seed_count >= 13:
        seeded.update(expected)
    expected.add("kms")
    if seed_count >= 14:
        seeded.add("kms")
    expected.update({"route53", "ses"})
    if seed_count >= 16:
        seeded.update(expected)
    expected.add("scheduler")
    if seed_count >= 17:
        seeded.add("scheduler")
    expected.add("cloudwatch")
    if seed_count >= 18:
        seeded.add("cloudwatch")
    expected.add("ec2")
    if seed_count >= 19:
        seeded.add("ec2")
    expected.add("kinesis")
    if seed_count >= 20:
        seeded.add("kinesis")
    expected.add("firehose")
    if seed_count >= 21:
        seeded.add("firehose")
    expected.add("route53resolver")
    if seed_count >= 22:
        seeded.add("route53resolver")
    expected.add("acm")
    if seed_count >= 23:
        seeded.add("acm")
    expected.add("dynamodbstreams")
    if seed_count >= 24:
        seeded.add("dynamodbstreams")
    expected.add("config")
    if seed_count >= 25:
        seeded.add("config")
    expected.add("ecr")
    if seed_count >= 26:
        seeded.add("ecr")
    expected.add("servicediscovery")
    if seed_count >= 27:
        seeded.add("servicediscovery")
    expected.add("appconfig")
    if seed_count >= 28:
        seeded.add("appconfig")
    expected.add("service-quotas")
    if seed_count >= 29:
        seeded.add("service-quotas")
    if set(services) != expected:
        raise RuntimeError(
            f"{sys.argv[3]} reported {sorted(services)}, expected {sorted(expected)}. "
            "Check LOCALSTACK_IMAGE and rebuild the current branch."
        )
    for name, metrics in services.items():
        assert metrics["disk_bytes"] > 0, name
        # Lambda has its own metadata snapshot plus a second S3 bucket for its code.
        count = 2 if name == "s3" else 1
        loads = count if phase != "upgrade" or seed_count > 6 else 1
        if phase == "upgrade" and name not in seeded:
            loads = 0
        assert metrics["loads"] == loads, (name, metrics)
        assert metrics["recoveries"] == (count if phase == "recover" else 0), name
        if phase == "recover":
            assert metrics["last_recovery_at"], name
        assert metrics["pending"] == (name in status["pending"])
    for event in ("loads", "saves", "recoveries"):
        assert sum(m[event] for m in services.values()) == status["snapshots"].get(event, 0)
    assert status["enabled"] and status["key_configured"]
    copies = len(expected) + 1  # Lambda uses a second S3 bucket.
    assert status["snapshots"].get("recoveries", 0) == (copies if phase == "recover" else 0)
    mirrors = list(Path("/var/lib/localstack/state").rglob("*.json.mirror"))
    assert len(mirrors) == copies
    for mirror in mirrors:
        assert "encrypted" in json.loads(mirror.read_bytes())
        assert mirror.read_bytes() == mirror.with_suffix("").read_bytes()
    if phase == "upgrade":
        expected = 0 if sys.argv[2] == "1" else 6
        assert status["snapshots"].get("upgrades", 0) == expected, status
    if phase == "recover":
        def put(index):
            return ssm.put_parameter(Name=f"/parallel/{index}", Value=str(index), Type="String")

        with ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(pool.map(put, range(64)))
        assert all(response["Version"] == 1 for response in responses)
        print("PASS 64 concurrent writes acknowledged")
    if phase == "restart":
        for index in range(64):
            value = ssm.get_parameter(Name=f"/parallel/{index}")["Parameter"]["Value"]
            assert value == str(index)
        acknowledged = int(Path("/var/lib/localstack/acknowledged").read_text())
        recovered = ssm.get_parameter(Name="/busy")["Parameter"]
        assert recovered["Version"] >= acknowledged >= 10
        assert recovered["Value"] == str(recovered["Version"])
        print("PASS 64 concurrent writes restored, last recorded acknowledgement",
              acknowledged, "recovered version", recovered["Version"])
print("PASS", phase)
PY
}

echo "Testing $seed -> $image"
offline -c 'import os; open("/original/test-key", "xb").write(os.urandom(32))'
seed_count=6
seed_options=()
if [[ ${SEED_ENCRYPTED:-0} == 1 ]]; then
    seed_options=(-e PERSISTENCE_KEY_FILE=/var/lib/localstack/test-key)
fi
start "$seed" "${seed_options[@]}"
exercise seed
if [[ $seed == "$image" && ${SEED_ENCRYPTED:-0} == 0 ]]; then check_acm memory; fi
if [[ ${SEED_ENCRYPTED:-0} == 1 ]]; then
    seed_count=$(docker exec "$container" "$python" -c '
import json, urllib.request
with urllib.request.urlopen("http://localhost:4566/_localstack/persistence", timeout=10) as response:
    print(len(json.load(response)["services"]))')
    case "$seed" in
        *:4.17.0|*:4.18.0-alpha.1) [[ $seed_count == 10 ]] ;;
        *:4.18.0-alpha.2|*:4.18.0-beta.1|*:4.18.0-rc.1|*:4.18.0|*:4.19.0-alpha.1) [[ $seed_count == 13 ]] ;;
        *:4.19.0-alpha.2) [[ $seed_count == 14 ]] ;;
        *:4.19.0-alpha.3|*:4.19.0-beta.1|*:4.19.0-rc.1|*:4.19.0|*:4.20.0-alpha.1) [[ $seed_count == 16 ]] ;;
        *:4.20.0-alpha.2) [[ $seed_count == 17 ]] ;;
        *:4.20.0-alpha.3) [[ $seed_count == 18 ]] ;;
        *:4.20.0-alpha.4|*:4.20.0-alpha.5|*:4.20.0-alpha.6) [[ $seed_count == 19 ]] ;;
        *:4.20.0-alpha.7|*:4.20.0-beta.1|*:4.20.0-rc.1|*:4.20.0|*:4.21.0-alpha.1|*:4.21.0-alpha.2) [[ $seed_count == 20 ]] ;;
        *:4.21.0-alpha.3) [[ $seed_count == 21 ]] ;;
        *:4.21.0-alpha.4) [[ $seed_count == 22 ]] ;;
        *:4.21.0-alpha.5|*:4.21.0-alpha.6) [[ $seed_count == 23 ]] ;;
        *:4.21.0-alpha.7) [[ $seed_count == 24 ]] ;;
        *:4.21.0-alpha.8) [[ $seed_count == 25 ]] ;;
        *:4.21.0-alpha.9) [[ $seed_count == 26 ]] ;;
        *:4.21.0-alpha.10) [[ $seed_count == 27 ]] ;;
        *:4.21.0-alpha.11) [[ $seed_count == 28 ]] ;;
        *:4.21.0-alpha.12|*:4.21.0-beta.1|*:4.21.0-beta.2|*:4.21.0-rc.1|*:4.21.0|*:4.22.0-alpha.1|*:4.22.0-alpha.2) [[ $seed_count == 29 ]] ;;
        *) [[ $seed_count == 6 || $seed_count == 10 || $seed_count == 13 || $seed_count == 14 || $seed_count == 16 || $seed_count == 17 || $seed_count == 18 || $seed_count == 19 || $seed_count == 20 || $seed_count == 21 || $seed_count == 22 || $seed_count == 23 || $seed_count == 24 || $seed_count == 25 || $seed_count == 26 || $seed_count == 27 || $seed_count == 28 || $seed_count == 29 ]] ;;
    esac
    if (( seed_count > 6 )); then exercise provision; fi
fi
stop
offline -m localstack.state.backup backup /original/state /original/before-upgrade
offline -m localstack.state.backup verify /original/before-upgrade
start "$image" -e PERSISTENCE_KEY_FILE=/var/lib/localstack/test-key \
    -e PERSISTENCE_BACKUP_INTERVAL=2 -e PERSISTENCE_BACKUP_RETENTION=2
exercise upgrade
check_lambda_mapping upgrade
docker exec -i "$container" "$python" - <<'PY'
import json
import time
from urllib.request import urlopen

url = "http://localhost:4566/_localstack/persistence"
def status():
    with urlopen(url, timeout=5) as response:
        return json.load(response)["backups"]

previous = status()["last_backup"]
observed = set()
for _ in range(60):
    time.sleep(1)
    report = status()
    current = report["last_backup"]
    # A concurrent write can defer the next backup while last_backup still names a valid copy.
    if report["last_error"] == "state_changed":
        continue
    if current and current != previous:
        assert report["last_success_at"] and report["last_error"] is None, report
        observed.add(current)
    if len(observed) >= 3:
        break
else:
    raise RuntimeError(f"Timed out waiting for rotation: {status()}")
PY
stop
latest=$(offline - <<'PY'
from pathlib import Path
copies = sorted(Path("/original/backups/scheduled").glob("scheduled-*"))
if len(copies) != 2:
    raise RuntimeError(f"Expected two retained backups, found {copies}")
print(copies[-1])
PY
)
strict() {
    docker run --pull never --rm --network none --entrypoint "$python" \
        -v "$original:/original:ro" -v "$restored:/restored" \
        -e PERSISTENCE_KEY_FILE=/original/test-key "$image" -m localstack.state.backup "$@"
}
strict verify --strict "$latest"
echo "PASS scheduled backup rotation"
offline -m localstack.state.backup verify /original/before-upgrade
# Damage a disposable copy. A rejected restore must leave the destination available.
offline - "$latest" <<'PYTHON'
import shutil
import sys
from pathlib import Path
from localstack.state.backup import restore

damaged = Path("/restored/damaged")
shutil.copytree(sys.argv[1], damaged)
for name in ("state.json", "state.json.mirror"):
    (damaged / "state/kms" / name).write_bytes(b"{")
target = Path("/restored/state")
try:
    restore(damaged, target, strict=True)
except ValueError as exc:
    assert "Backup integrity verification failed" in str(exc), exc
else:
    raise AssertionError("Restore accepted a damaged backup")
assert not target.exists()
print("PASS damaged backup rejected before restore")
PYTHON
strict restore --strict "$latest" /restored/state
offline - <<'PY'
import shutil
from pathlib import Path
shutil.copy("/original/test-key", "/restored/test-key")
for mirror in Path("/restored/state").rglob("*.json.mirror"):
    primary = mirror.with_suffix("")
    if "s3" in primary.parts:
        primary.unlink()
    else:
        primary.write_bytes(b"{")
PY
volume=$restored
start "$image" -e PERSISTENCE_KEY_FILE=/var/lib/localstack/test-key
exercise recover
check_lambda_mapping recover

# Keep writing until SIGKILL. Record the last completed request outside the snapshot.
docker exec -d "$container" "$python" -c '
from pathlib import Path
import boto3

session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
region = next(r for r in session.get_available_regions("s3") if r.startswith("eu-"))
ssm = session.client("ssm", region_name=region, endpoint_url="http://localhost:4566")
ack = Path("/var/lib/localstack/acknowledged")
for version in range(1, 10001):
    response = ssm.put_parameter(Name="/busy", Type="String", Value=str(version), Overwrite=True)
    assert response["Version"] == version
    ack.with_suffix(".tmp").write_text(str(version))
    ack.with_suffix(".tmp").replace(ack)
    if version == 10:
        Path("/tmp/writing").touch()
'
for ((i=0; i<100; i++)); do
    if docker exec "$container" test -f /tmp/writing; then break; fi
    sleep 0.2
done
if ((i == 100)); then
    echo "Timed out waiting for the active writer" >&2
    exit 1
fi
docker kill "$container" >/dev/null
docker rm "$container" >/dev/null
container=
start "$image" -e PERSISTENCE_KEY_FILE=/var/lib/localstack/test-key
exercise restart
check_lambda_mapping restart
stop
start "$image" -e PERSISTENCE_KEY_FILE=/var/lib/localstack/test-key
check_stack deleted
check_workflow deleted
check_kms deleted
check_dns_email deleted
check_scheduler deleted
check_cloudwatch deleted
check_ec2 deleted
check_kinesis deleted
check_firehose deleted
check_resolver deleted
check_acm deleted
check_dynamodbstreams deleted
check_config deleted
check_ecr deleted
check_cloud_map deleted
check_appconfig deleted
check_quotas deleted
check_lambda_mapping deleted
check_stack_key deleted
check_infrastructure deleted
stop
# Restore the pre-upgrade backup on its original image without reusing upgraded state.
rollback=$(docker volume create)
docker run --pull never --rm --network none --entrypoint "$python" \
    -v "$original:/original:ro" -v "$rollback:/rollback" "$image" -c '
import shutil
from pathlib import Path
from localstack.state.backup import restore
restore(Path("/original/before-upgrade"), Path("/rollback/state"))
shutil.copy("/original/test-key", "/rollback/test-key")
'
volume=$rollback
start "$seed" "${seed_options[@]}"
exercise rollback
stop
echo "PASS all twenty-nine services"
