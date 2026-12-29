#!/usr/bin/env bash
# Verify both providers in independent offline volumes, killing the gateway between phases.
set -euo pipefail
image=${LOCALSTACK_IMAGE:-nimbora-community:4.21.0-alpha.11}
container=
volume=
cleanup() {
    if [[ -n $container ]]; then docker rm -f "$container" >/dev/null || true; fi
    if [[ -n $volume ]]; then docker volume rm "$volume" >/dev/null || true; fi
}
trap cleanup EXIT
for provider in default v2; do
    echo "Testing DynamoDB Streams ($provider)"
    volume=$(docker volume create)
    options=()
    if [[ $provider == v2 ]]; then options=(-e PROVIDER_OVERRIDE_DYNAMODB=v2); fi
    for phase in upgrade recover restart deleted; do
        container=$(docker run -d --pull never --network none -v "$volume:/var/lib/localstack" \
            -e SERVICES=ssm,dynamodb,dynamodbstreams,kinesis -e PERSISTENCE=1 "${options[@]}" "$image")
        for ((i=0; i<90; i++)); do
            if docker exec "$container" curl -fsS http://localhost:4566/_localstack/health >/dev/null 2>&1; then
                break
            fi
            sleep 1
        done
        docker exec -i -e CHECK_STREAM_LIFECYCLE=1 "$container" /opt/code/localstack/.venv/bin/python - "$phase" \
            <"$(dirname "$0")/check_dynamodbstreams_persistence.py"
        docker rm -f "$container" >/dev/null
        container=
    done
    docker volume rm "$volume" >/dev/null
    volume=
done
