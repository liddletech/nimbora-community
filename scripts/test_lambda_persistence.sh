#!/usr/bin/env bash
# Requires a trusted local Docker daemon and access to the Python Lambda runtime image.
set -euo pipefail
image=${LOCALSTACK_IMAGE:-nimbora-community:4.17.0-alpha.5}
docker image inspect "$image" >/dev/null
volume=$(docker volume create)
name="lambda-test-${volume:0:12}"
network=
container=
cleanup() {
    if [[ -n $container ]]; then docker rm -f "$container" >/dev/null || true; fi
    if [[ -n $network ]]; then docker network rm "$network" >/dev/null || true; fi
    docker volume rm "$volume" >/dev/null || true
}
trap cleanup EXIT
network=$(docker network create "$name")
for phase in create restore deleted; do
    container=$(docker run -d --pull never --name "$name" --network "$network" \
        -v "$volume:/var/lib/localstack" -v /var/run/docker.sock:/var/run/docker.sock \
        -e MAIN_CONTAINER_NAME="$name" -e LAMBDA_DOCKER_NETWORK="$name" \
        -e LAMBDA_KEEPALIVE_MS=0 -e PERSISTENCE=1 -e DISABLE_EVENTS=1 "$image")
    docker exec "$container" curl -fsS --retry 40 --retry-delay 1 --retry-connrefused \
        --max-time 5 http://localhost:4566/_localstack/health >/dev/null 2>&1
    docker exec -i "$container" /opt/code/localstack/.venv/bin/python - "$phase" <<'PY'
import io
import json
import sys
import time
import zipfile

import boto3

phase = sys.argv[1]
session = boto3.Session(aws_access_key_id="test", aws_secret_access_key="test")
region = next(r for r in session.get_available_regions("lambda") if r.startswith("eu-"))
iam, functions, logs = [
    session.client(service, region_name=region, endpoint_url="http://localhost:4566")
    for service in ("iam", "lambda", "logs")
]
name = "restart-demo"

def package(value):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("index.py", f"""import os
def handler(event, context):
    print('persist-{value}')
    return ['{value}', os.environ['MODE']]
""")
    return stream.getvalue()

def check_log(marker):
    for _ in range(30):
        try:
            events = logs.filter_log_events(logGroupName=f"/aws/lambda/{name}")["events"]
            if any(marker in event["message"] for event in events):
                return
        except logs.exceptions.ResourceNotFoundException:
            pass
        time.sleep(1)
    raise AssertionError(f"Missing Lambda log entry {marker}")

def wait(waiter, **kwargs):
    functions.get_waiter(waiter).wait(FunctionName=name, WaiterConfig={"Delay": 1, "MaxAttempts": 120}, **kwargs)

if phase == "deleted":
    assert not functions.list_functions()["Functions"]
    check_log("persist-second")
    print("PASS deletion after recreation")
    sys.exit(0)

if phase == "create":
    trust = {"Version":"2012-10-17","Statement":[{"Effect":"Allow",
        "Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}
    role = iam.create_role(RoleName="worker", AssumeRolePolicyDocument=json.dumps(trust))["Role"]
    functions.create_function(FunctionName=name, Runtime="python3.12", Role=role["Arn"],
        Handler="index.handler", Code={"ZipFile": package("first")}, Timeout=20,
        Environment={"Variables":{"MODE":"original"}}, Tags={"env":"test"})
    wait("function_active_v2")
    version = functions.publish_version(FunctionName=name)["Version"]
    wait("function_active_v2", Qualifier=version)
    functions.create_alias(FunctionName=name, Name="live", FunctionVersion=version)
    functions.add_permission(FunctionName=name, Qualifier="live", StatementId="logs",
        Action="lambda:InvokeFunction", Principal="logs.amazonaws.com")
    functions.update_function_code(FunctionName=name, ZipFile=package("second"))
    wait("function_updated_v2")
    functions.update_function_configuration(FunctionName=name, Environment={"Variables":{"MODE":"updated"}})
    wait("function_updated_v2")
    result = functions.invoke(FunctionName=name, Qualifier="live", Payload=b"{}")
    assert json.load(result["Payload"]) == ["first", "original"]
    check_log("persist-first")
else:
    check_log("persist-first")
    print("PASS restored Lambda logs")
    role = iam.get_role(RoleName="worker")["Role"]
    wait("function_active_v2")
    wait("function_active_v2", Qualifier="1")
    assert functions.get_alias(FunctionName=name, Name="live")["FunctionVersion"] == "1"
    policy = json.loads(functions.get_policy(FunctionName=name, Qualifier="live")["Policy"])
    assert policy["Statement"][0]["Sid"] == "logs"
    fn = functions.get_function(FunctionName=name)
    assert fn["Configuration"]["Role"] == role["Arn"]
    assert fn["Tags"] == {"env":"test"}
    for qualifier, expected in (("live", ["first","original"]), ("$LATEST", ["second","updated"])):
        result = functions.invoke(FunctionName=name, Qualifier=qualifier, Payload=b"{}")
        payload = json.load(result["Payload"])
        assert "FunctionError" not in result and payload == expected, payload
        print("PASS invocation", qualifier, payload)
    check_log("persist-second")
    other_region = next(r for r in session.get_available_regions("lambda") if r != region)
    other = session.client("lambda", region_name=other_region, endpoint_url="http://localhost:4566")
    assert not other.list_functions()["Functions"]
    assert functions.publish_version(FunctionName=name)["Version"] == "2"
    wait("function_active_v2", Qualifier="2")
    print("PASS region isolation and version numbering")
    functions.delete_function(FunctionName=name)
print("PASS", phase)
PY
    docker stop -t 30 "$container" >/dev/null
    docker rm "$container" >/dev/null
    container=
done
