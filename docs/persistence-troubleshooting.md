# Troubleshooting persistence

[Configuration](persistence-configuration.md) · [Recovery and restore](persistence.md#restore-to-a-fresh-volume)

## Backup diagnostics in 4.20.0

```bash
curl -fsS http://localhost:4566/_localstack/persistence | jq '.backups'
```

Compare `last_failure_at` and `last_success_at` in UTC. The scheduler retries
at the next interval. Success clears `last_error` and keeps the previous
failure time. The category excludes resource names, paths and key material.

| Last error | What to check |
| --- | --- |
| `snapshot_integrity` | Check the original key, snapshot mirrors, S3 bodies and Lambda deployment files. Preserve the volume before attempting recovery. |
| `database_integrity` | Check the DynamoDB database on a copy of the stopped volume. Restore a verified backup if needed. |
| `state_changed` | Let stack operations finish and pause writes before retrying. |
| `filesystem` | Check mount permissions and free space. |
| `backup_failed` | Review container logs locally and redact sensitive details before sharing. |

Service diagnostics also record the most recent load or save error time
(`last_error_at`) and mirror recovery time (`last_recovery_at`). These
timestamps describe events during the current process. For legacy plaintext
snapshots, complete migration with the intended key before running
[strict verification](persistence.md#strict-verification-in-4200).

## Start with the running container

Run these commands from the repository root. The examples use Docker
Compose, curl and jq. Inspect logs locally and redact sensitive values
before sharing them.

```sh
docker compose config --images
docker compose ps -a
docker compose logs --tail 60 localstack
curl -iS http://localhost:4566/_localstack/health
curl -fsS http://localhost:4566/_localstack/persistence | jq .
```

The first command shows the configured image. The second shows the
container actually created. The health endpoint should report `4.20.0`.
The persistence endpoint reports runtime counters. It does not verify
the entire volume.

## Missing keys, DNS answers or templates in 4.20.0

- For [KMS](kms-persistence.md), check that the original 32-byte snapshot key
  is mounted at `PERSISTENCE_KEY_FILE`. Preserve the volume and both snapshot
  copies if loading fails. Without a key, new keys stay in memory.
- For [Route 53](dns-email-persistence.md), list records through the API first.
  Check `ROUTE53_LOCAL_DNS=1` and query the container resolver directly.
  Only simple public A, AAAA and CNAME records in the default account and
  commercial partition are published locally.
- For [SES](dns-email-persistence.md), list templates in the original account
  and region with the SES v1 client. Use `test-render-template` with the
  expected template data to check rendering independently of message delivery.

## Missing schedules or alarm notifications in 4.20.0

- For [Scheduler](scheduler-persistence.md) on 4.20.0-alpha.2 or later, use
  `awslocal scheduler get-schedule --group-name GROUP --name NAME` with the
  original account and region. Check the target ARN and enabled state. A
  missed invocation during downtime is not replayed on restore.
- For [CloudWatch metric alarms](cloudwatch-persistence.md) on Alpha.3,
  use `awslocal cloudwatch describe-alarms --alarm-names NAME` and check
  `ActionsEnabled`, `StateValue` and `AlarmActions`. A restored alarm that
  stays in ALARM does not resend its previous notification. Check the metric
  dimensions, evaluation period and SNS subscription before testing a new transition.

- On Alpha.5, check the composite rule with
  `awslocal cloudwatch describe-alarms --alarm-types CompositeAlarm`.
  Confirm that each child ARN exists in the same account and region.
  Use `awslocal cloudwatch describe-alarm-history --alarm-name NAME`
  to check transitions. If metric samples are missing, verify that
  `cloudwatch/metrics.db` was restored with the snapshot.

## Missing Kinesis records after restart

Use [Alpha.7 or later](kinesis-persistence.md) with the original account,
region and volume. Check `KINESIS_PERSISTENCE`, then call
`awslocal kinesis describe-stream --stream-name NAME`. Check retention
and obtain a new iterator for each shard, including closed parents.
An iterator starting at `LATEST` will skip existing records.

## Missing EC2 resources after restart

Starting with 4.20.0-alpha.4, check the original account, region and volume. Compare
`awslocal ec2 describe-vpcs` and `awslocal ec2 describe-subnets` with the
saved IDs. Use `awslocal ec2 describe-security-group-rules` for rule IDs.
[EC2 network recovery](ec2-persistence.md) rebuilds local routes and default
ACL entries. For custom routing, use Alpha.6 or later and compare
`awslocal ec2 describe-route-tables`, `awslocal ec2 describe-nat-gateways`
and `awslocal ec2 describe-network-acls` with your saved IDs.
Alpha.4 and Alpha.5 snapshots did not record custom routing.

## Empty response, HTTP 404 or connection refused

Use `curl -iS http://localhost:4566/_localstack/persistence` to see the
HTTP status even when the body is empty. A 404 can mean an alpha or
upstream image is running. A refused connection can mean startup is
incomplete or the gateway port is unavailable.

```sh
docker ps --filter publish=4566 --format '{{.Names}} {{.Image}} {{.Ports}}'
docker compose logs --tail 30 localstack
```

Identify the port owner before stopping anything. Wait for `Ready.` or
resolve the port conflict. If the image is wrong, follow the
[upgrade steps](persistence.md#build-and-upgrade). Rebuilding the image
alone leaves the running container unchanged.

## Data disappeared after recreation

Check the active mount and whether the running process sees persistence.

```sh
docker inspect "$(docker compose ps -q localstack)" |
  jq '.[0].Mounts[] | select(.Destination == "/var/lib/localstack") | {Source, Destination}'
curl -fsS http://localhost:4566/_localstack/persistence |
  jq '{enabled, save_strategy, pending, key_configured}'
```

Compare the source directory with your original `LOCALSTACK_VOLUME_DIR`.
Check shell overrides and confirm that the client uses the same account
and region. With persistence disabled the emulator ignores saved files.
Preserve the original directory before changing mounts. Use one writer
per volume.

If only recent changes disappeared, check the
[save mode](persistence-configuration.md#choose-a-durability-policy).
Manual changes require an explicit flush even on a normal stop. For
DynamoDB also check `DYNAMODB_IN_MEMORY` and avoid the MANUAL strategy.
A backup can only recover changes that reached disk before that copy.

## Empty statistics or missing backup directory

Counters restart at zero, and services normally load on first use. Read
an existing resource, then inspect its service. The scheduler waits one
interval before the first attempt and skips empty state.

```sh
docker compose exec -T localstack awslocal ssm describe-parameters --max-results 1 --query 'length(Parameters)'
curl -fsS http://localhost:4566/_localstack/persistence | jq '{ssm: .services.ssm, backups}'
docker compose exec -T localstack ls -lt /var/lib/localstack/backups/scheduled
```

If `backups.enabled` is false, check that persistence is on, the backup
interval is positive and retention is at least one. The directory may
be absent before the first attempt. Check `last_backup` after a full
interval. A null value means this process has yet to publish a copy.

## Failed writes or repeated backup failures

```sh
docker compose exec -T localstack df -h /var/lib/localstack
docker compose exec -T localstack ls -ld /var/lib/localstack /var/lib/localstack/state
docker compose logs --tail 200 localstack | grep -Ei 'backup|snapshot|flush|permission|space'
curl -sS -i -X POST http://localhost:4566/_localstack/persistence/flush
```

The POST attempts to commit all pending deferred snapshots. HTTP 500
lists the services that failed. Correct space or ownership problems and
retry while the container is running. Scheduled backups can fail if files
change during copying. Pause writers and allow the next attempt to finish.
If failures continue, take an [offline backup](persistence.md#build-and-upgrade)
before investigating. A failed attempt does not trigger retention pruning.

## Key errors or corrupted snapshots

```sh
docker compose exec -T localstack sh -c 'test -n "$PERSISTENCE_KEY_FILE" && wc -c < "$PERSISTENCE_KEY_FILE"'
curl -fsS http://localhost:4566/_localstack/persistence |
  jq '.services | map_values({load_errors, recoveries, mirror_repairs})'
```

For encrypted snapshots the first command should print `32`. A configured
path and correct length cannot prove that the key matches. Restore the
original key and overlay. Never overwrite an existing key to fix a read
error. Do not share key contents.

A valid mirror can repair a missing or corrupt primary on load. If both
copies are damaged, the format is unsupported, or S3 object files are
missing, preserve the volume and [restore a verified backup](persistence.md#restore-to-a-fresh-volume)
with the matching image and key. Avoid editing snapshot files by hand.
