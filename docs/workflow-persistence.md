# Workflow and REST API persistence in 4.18.0

[Pull 4.18.0](../README.md#test-4180-locally) and use a separate
volume. Set `PERSISTENCE=1` and mount the same volume at
`/var/lib/localstack` across recreations. Version 4.17.0
supports ten of the [13 services](persistence.md#persistence-support).
The three additional services use the default providers. If you restrict
`SERVICES`, include `events,stepfunctions,apigateway` and the services
your rules, workflows and integrations call.

| Service | Preserved data | Recovery behavior |
| --- | --- | --- |
| EventBridge | Buses, policies, user rules, tags and target configuration | Startup rebuilds delivery clients and schedules. Disabled schedules stay disabled. |
| Step Functions | State machines, tags, versions, aliases and Standard execution records | Completed history remains readable. Interrupted executions become `ABORTED` with an `ExecutionInterrupted` error. |
| API Gateway | REST APIs, resources, methods, integrations, deployments and stages | The active stage serves the frozen deployment. Later draft edits stay separate until deployment. |

## Recovery limits

- EventBridge does not replay events missed during downtime. Archives,
  replays, managed rules, connections and API destinations are outside this
  snapshot. A restored target still needs its destination and permissions.
  Scheduled deliveries can resume on startup. Isolate test volumes from
  production endpoints.
- Step Functions saves execution history at snapshot boundaries, including
  completion. A crash can lose events after the last checkpoint. Workers,
  callbacks, activities, live map runs and Express execution history are
  excluded. Check any external side effects before starting a replacement
  execution. Restoring a snapshot never runs a task again automatically.
- API Gateway support covers the REST API provider. HTTP and WebSocket APIs,
  custom domain mappings, usage plans, API keys and VPC links are outside
  this scope. Restore any external integration dependencies separately.

## Protect and inspect state

Definitions, event patterns, targets, stage variables, request templates,
execution inputs and outputs can contain secrets. Use synthetic data and
[enable JSON encryption](persistence.md#optional-json-encryption) before
writing sensitive state. Keep the original key for strict verification
and restore. Each service has its own mirrored snapshot and follows the
[configured save strategy](persistence-configuration.md). Pause writers,
wait for workflows to finish and flush pending saves before an offline
backup. A backup captures persisted data across services without providing
a single transactional checkpoint.

```bash
curl -fsS http://localhost:4566/_localstack/persistence |
  jq '.services | {events, stepfunctions, apigateway}'
```

## Test recovery

Run these checks from the repository root after [building the release candidate](../README.md#test-4190-rc1-locally).
The script creates isolated volumes and uses the local emulator only.

```bash
export LOCALSTACK_IMAGE=nimbora-community:4.19.0-rc.1
bash scripts/test_persistence.sh
for version in 4.18.0 4.19.0-beta.1; do
  docker pull "liddletech/nimbora-community:$version"
  SEED_IMAGE="liddletech/nimbora-community:$version" SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
done
```

Strict verification rejects missing active REST deployments, mismatched
EventBridge target IDs and out-of-order execution histories. External target
availability is checked by the integration test through delivery.

The encrypted test seeds thirteen services on 4.18.0 and sixteen on 4.19.0-beta.1. It exercises scheduled backups, strict restore,
mirror recovery, a forced restart, deletion and rollback. It checks delivery
to both SQS and Step Functions, successful and interrupted execution histories, and invocation of a
deployed MOCK integration before the first API Gateway management request.
Rollback restores the pre-upgrade backup to a fresh volume.
