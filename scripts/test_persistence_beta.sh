#!/usr/bin/env bash
# Exercise the local image without publishing ports or mounting existing state.
set -euo pipefail
beta=${LOCALSTACK_IMAGE:-localstack:4.15.0-beta.1}
seed=${ALPHA_IMAGE:-$beta}
docker image inspect "$beta" "$seed" >/dev/null
container=
original=
restored=
cleanup() {
    if [[ -n $container ]]; then docker rm -f "$container" >/dev/null || true; fi
    if [[ -n $original ]]; then docker volume rm "$original" >/dev/null || true; fi
    if [[ -n $restored ]]; then docker volume rm "$restored" >/dev/null || true; fi
}
trap cleanup EXIT
original=$(docker volume create)
restored=$(docker volume create)
volume=$original
python=/opt/code/localstack/.venv/bin/python

start() {
    container=$(docker run --pull never -d --network none -v "$volume:/var/lib/localstack" \
        -e PERSISTENCE=1 -e SERVICES=ssm,s3,dynamodb,dynamodbstreams,secretsmanager,sqs,sns \
        "${@:2}" "$1")
    for ((i=0; i<90; i++)); do
        if docker exec "$container" curl -fsS http://localhost:4566/_localstack/health >/dev/null 2>&1; then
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
        -v "$original:/original" -v "$restored:/restored" "$beta" "$@"
}

exercise() {
    docker exec -i "$container" "$python" - "$1" <<'PY'
import json
import sys
import urllib.request
from pathlib import Path

import boto3

phase = sys.argv[1]
endpoint = "http://localhost:4566"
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
else:
    assert ssm.get_parameter(Name="/demo/key")["Parameter"]["Value"] == "hello"
    assert s3.get_object(**obj)["Body"].read() == b"object"
    assert db.get_item(TableName="Example", Key=key)["Item"] == key
    assert secrets.get_secret_value(SecretId="demo/example")["SecretString"] == "synthetic"
    url = sqs.get_queue_url(QueueName="events")["QueueUrl"]
    assert sqs.receive_message(QueueUrl=url, VisibilityTimeout=0)["Messages"][0]["Body"] == "message"
    assert sns.list_topics()["Topics"][0]["TopicArn"].endswith(":updates")
    with urllib.request.urlopen(endpoint + "/_localstack/persistence") as response:
        status = json.load(response)
    print(status)
    assert status["enabled"] and status["key_configured"]
    assert status["snapshots"].get("recoveries", 0) == (6 if phase == "recover" else 0)
    mirrors = list(Path("/var/lib/localstack/state").rglob("*.json.mirror"))
    assert len(mirrors) == 6
    for mirror in mirrors:
        assert "encrypted" in json.loads(mirror.read_bytes())
        assert mirror.read_bytes() == mirror.with_suffix("").read_bytes()
print("PASS", phase)
PY
}

echo "Seeding disposable state with $seed"
start "$seed"
exercise seed
stop
offline -c 'import os; open("/original/test-key", "xb").write(os.urandom(32))'
start "$beta" -e PERSISTENCE_KEY_FILE=/var/lib/localstack/test-key
exercise upgrade
stop
offline -m localstack.state.backup backup /original/state /original/backup
offline -m localstack.state.backup verify /original/backup
offline -m localstack.state.backup restore /original/backup /restored/state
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
start "$beta" -e PERSISTENCE_KEY_FILE=/var/lib/localstack/test-key
exercise recover
docker kill "$container" >/dev/null
docker rm "$container" >/dev/null
container=
start "$beta" -e PERSISTENCE_KEY_FILE=/var/lib/localstack/test-key
exercise restart
stop
echo "PASS all six services"
