# Nimbora-Community persistence

Start with the [quickstart](../README.md#quickstart) for a new installation.
For an existing volume, follow [Build and upgrade](#build-and-upgrade).
Persistence defaults to off.

[Configuration](persistence-configuration.md) · [Troubleshooting](persistence-troubleshooting.md) ·
[Architecture](persistence-architecture.md) · [Release history](../CHANGELOG.md)

The [4.21.0 release candidate](#new-in-4210-rc1) adds nine services to the
20 supported by stable 4.20.0. Use a separate volume to test the candidate.

## Persistence support

Version 4.20.0 supports **20 persistent services**. KMS requires a snapshot key.
The first 16 services also support recovery from 4.19.0.

| Service | What survives a restart | Optional JSON encryption | Save strategy | Scheduled backups |
| --- | --- | --- | --- | --- |
| [SSM Parameter Store](ssm-persistence.md) | Parameters, versions, labels and tags | Entire snapshot | Configurable | Yes |
| [DynamoDB](dynamodb-persistence.md) | Tables, items, tags and TTL settings | Metadata only | Native database and synchronous metadata | Yes |
| [S3](s3-persistence.md) | Buckets, objects, versions and multipart uploads | Metadata only | Synchronous | Yes |
| [Secrets Manager](secretsmanager-persistence.md) | Secret values, versions, stages and tags | Entire snapshot | Configurable | Yes |
| [SQS](messaging-persistence.md) | Queues, messages, visibility and FIFO state | Entire snapshot | Configurable | Yes |
| [IAM](iam-persistence.md) | Users, groups, roles, profiles and policies | Entire snapshot, required for user access keys | Configurable | Yes |
| [Lambda](lambda-persistence.md) | Functions, versions, aliases, policies, tags and deployment ZIPs | Configuration only | Configurable metadata, synchronous S3 archives | Yes |
| [CloudFormation](stack-and-log-persistence.md#cloudformation) | v2 stack definitions, history, exports and mappings | Entire snapshot | Configurable | Yes |
| [CloudWatch Logs](stack-and-log-persistence.md#cloudwatch-logs) | Groups, streams, events, tags and retention | Entire snapshot | Configurable | Yes |
| [SNS](messaging-persistence.md) | Topics, subscriptions and filters | Entire snapshot | Configurable | Yes |
| [EventBridge](workflow-persistence.md) | Buses, user rules and targets | Entire snapshot | Configurable | Yes |
| [Step Functions](workflow-persistence.md) | State machines, versions, aliases and Standard execution history | Entire snapshot | Configurable | Yes |
| [API Gateway](workflow-persistence.md) | REST APIs, resources, stages and frozen deployments | Entire snapshot | Configurable | Yes |
| [KMS](kms-persistence.md) | Keys, aliases, grants, policies, tags and rotation history | Required | Configurable | Yes |
| [Route 53](dns-email-persistence.md) | Hosted zones, record sets and tags | Entire snapshot | Configurable | Yes |
| [SES](dns-email-persistence.md) | Verified identities, templates and configuration sets | Entire snapshot | Configurable | Yes |

### New in 4.20.0

These four services support configurable save strategies and scheduled backups.

| Service | What survives a restart | Encryption and limits |
| --- | --- | --- |
| [EventBridge Scheduler](scheduler-persistence.md) | Groups, schedules, time zones and target configuration | JSON snapshot. Missed invocations are not replayed. |
| [CloudWatch](cloudwatch-persistence.md) | Metric and composite alarms, transitions and metric samples | JSON encryption covers alarms and history. Protect the SQLite metrics file separately. |
| [EC2 networking](ec2-persistence.md) | VPCs, subnets, security groups, routes, gateways, NAT dependencies and network ACLs | JSON snapshot. Instances and standalone network interfaces are excluded. |
| [Kinesis Data Streams](kinesis-persistence.md) | Streams, tags, shards and retained records with original sequence numbers | JSON snapshot. Temporary working files and legacy account files remain plaintext. Use fresh iterators. |

### New in 4.21.0-rc.1

These nine additions bring recovery coverage to **29 services**. AppConfig and
AppConfig Data share a store and count as one service.

| Service | What survives a restart | Limits and upgrade steps |
| --- | --- | --- |
| [Firehose](firehose-persistence.md) | Direct PUT stream settings, destination ID and tags | One S3 or Extended S3 destination. In-flight records are excluded. |
| [Route 53 Resolver](route53resolver-persistence.md) | DNS Firewall configuration and VPC associations | Configuration only. DNS filtering is not enforced. |
| [Certificate Manager](acm-persistence.md) | Certificate bundles, private keys, ARNs and tags | Set `PERSISTENCE_KEY_FILE` before creating certificates. Without it, new certificates are memory-only. |
| [DynamoDB Streams](dynamodbstreams-persistence.md) | Stream identity, shard mappings and retained records | The default provider requires persistent Kinesis and disk-backed DynamoDB. [Check existing mappings before shutdown](dynamodbstreams-persistence.md#upgrading-from-versions-before-4210-alpha7). |
| [AWS Config](config-persistence.md) | Recorders, status, delivery channels and managed rule definitions | [Export older definitions before shutdown](config-persistence.md#upgrades-and-backups). |
| [Private ECR](ecr-persistence.md) | Repository settings, policies, tags and image manifests | No layer storage, Docker login, push or pull. |
| [Cloud Map](servicediscovery-persistence.md) | HTTP namespaces, services, instances, tags and custom health | HTTP discovery only. |
| [AppConfig](appconfig-persistence.md) | Applications, environments, hosted freeform versions and deployments | Start a new AppConfig Data session after restart. |
| [Service Quotas](servicequotas-persistence.md) | Regional quota overrides for VPC, EC2 and Lambda | Overrides change query responses only. |

**Use ON_REQUEST for immediate saves.** MANUAL disables automatic
DynamoDB metadata persistence. Backups include only data already on disk.
Protect S3 object bodies, DynamoDB files, CloudWatch metrics, legacy Kinesis files and backups with encrypted storage.
Use synthetic development data and one running instance per volume.

## Build and upgrade

Check the [supported direct upgrades and rollback steps](UPGRADE-POLICY.md)
before changing versions. Historical prerelease migrations are best effort.

> **AWS Config upgrade warning** — Versions before 4.21.0-alpha.8 kept Config definitions in memory. [Export them before stopping your container](config-persistence.md#upgrades-and-backups).

> **DynamoDB Streams upgrade warning** — The default provider cannot recover
> mappings lost before 4.21.0-alpha.7. Before stopping the old container,
> [finish processing pending records and save events needed for replay](dynamodbstreams-persistence.md#upgrading-from-versions-before-4210-alpha7).

Run these commands from the repository root with Docker Compose v2, Bash
and curl. The monitoring examples use jq. Keep your existing
`LOCALSTACK_VOLUME_DIR` setting (default `./volume`) when upgrading.

```sh
docker pull liddletech/nimbora-community:4.20.0
export LOCALSTACK_IMAGE=liddletech/nimbora-community:4.20.0 PERSISTENCE=1
```

4.20.0 reads snapshots from 4.19.0. Keep your existing
save strategy, backup settings and encryption key when upgrading.
Your running container keeps its current
image until you recreate it.

**For a fresh volume**, skip to [optional encryption](#optional-json-encryption)
or [start and monitor](#start-and-monitor).

**For an existing volume**, pause writers before switching images. If your
current container uses deferred saves, flush it before stopping.
Check that `failed` and `pending` are empty.

```sh
curl -fsS -X POST http://localhost:4566/_localstack/persistence/flush
curl -fsS http://localhost:4566/_localstack/persistence | jq .pending
```

Stop the current container and take an offline backup before starting 4.20.0.
Run the helper with the original image. This example assumes you're upgrading
from 4.19.0. Substitute your current tag if different.

```sh
docker compose stop localstack
state_tool() {
  LOCALSTACK_IMAGE=liddletech/nimbora-community:4.19.0 docker compose run --rm --no-deps -T --entrypoint /opt/code/localstack/.venv/bin/python \
    localstack -m localstack.state.backup "$@"
}
state_tool backup /var/lib/localstack/state /var/lib/localstack/backups/before-4.20.0
state_tool verify /var/lib/localstack/backups/before-4.20.0
```

Check that both commands succeed before continuing. Use a fresh backup
name each time. Copy the entire backup directory to
separate protected storage. Verification checks the file inventory and
SHA-256 hashes against the manifest. It cannot detect damage already present
when the backup was taken. Trust only backups from a known source.

## Optional JSON encryption

To enable AES-256-GCM before startup, keep a 32-byte raw key outside the
volume and repository. Generate it once and back it up securely. Skip the
generation command when reusing a key.

```sh
export LOCALSTACK_SNAPSHOT_KEY="$HOME/.localstack-snapshot-key"
(umask 077; set -C; openssl rand 32 > "$LOCALSTACK_SNAPSHOT_KEY")
export COMPOSE_FILE=docker-compose.yml:docker-compose.encrypted.yml
```

Keep these exports for every subsequent launch. Each service upgrades its
JSON snapshots and mirrors on load. Existing plaintext backups, S3 object
bodies, native DynamoDB database files, CloudWatch metrics and Kinesis working files remain outside this encryption.
Use encrypted storage for the whole volume and backups. Losing the key makes
encrypted snapshots unreadable. For rollback, use the original image and a fresh volume restored from the
pre-upgrade backup. Keep the original encryption settings.

## Choose when to save

The example below changes the default save policy for the current shell.
Skip it to keep synchronous writes.

The following options apply to all supported services except S3 and DynamoDB.
See the [save strategy details](persistence-configuration.md) for storage exceptions.
Set them before recreating the container. Leave PERSISTENCE=1 enabled.

| SNAPSHOT_SAVE_STRATEGY | When pending changes reach disk |
| --- | --- |
| ON_REQUEST (default) | Before each successful mutation returns |
| SCHEDULED | After SNAPSHOT_FLUSH_INTERVAL seconds from the first pending change, and on graceful shutdown |
| ON_SHUTDOWN | On graceful shutdown |
| MANUAL | Only on an explicit flush |

For example, to batch disk writes for up to five seconds under normal operation:

```sh
export SNAPSHOT_SAVE_STRATEGY=SCHEDULED SNAPSHOT_FLUSH_INTERVAL=5
docker compose up -d --wait --force-recreate
# Once ready, make several changes and inspect the pending services
curl -fsS http://localhost:4566/_localstack/persistence
curl -fsS -X POST http://localhost:4566/_localstack/persistence/flush
```

The interval defaults to 15 seconds and must be a positive integer in scheduled
mode. Each service keeps its latest serialized JSON in process memory, even
when disk encryption is enabled. Repeated changes share one checksum, optional
encryption operation and disk write per flush. Snapshot upgrades
and repairs during load always write immediately.

**Deferred modes can lose acknowledged changes on a crash or forced stop.**
Manual mode also discards unflushed changes on a normal stop. Before taking
a backup, pause writers, flush and check that pending is empty, then stop
LocalStack. A flush returns flushed and failed service lists. HTTP 500 means
at least one write failed. Failed snapshots stay pending while running.
Scheduled mode retries on the next interval. Check logs for shutdown errors.

S3 continues to save synchronously. DynamoDB keeps its existing database
behavior. **Avoid MANUAL when relying on DynamoDB persistence** because it
disables automatic DynamoDB metadata persistence. The flush endpoint only
covers the configurable services above.

## Start and monitor

```sh
docker compose up -d --wait --force-recreate
# After LocalStack is ready
docker compose ps
curl -fsS http://localhost:4566/_localstack/health | jq .version
curl -fsS http://localhost:4566/_localstack/persistence
```

Check that the health endpoint reports `4.20.0`. The persistence
endpoint reports whether persistence is enabled and a key path is
configured. Snapshot counters reset at process start and appear after the
first event. Services normally load on first use. Check recoveries,
mirror_repairs, load_errors and save_errors after accessing your resources.
The endpoint does not verify the volume or validate the key.

Each synchronous JSON save atomically replaces the primary and then its
.mirror with the same revision. Allow space for two copies and temporary
writes. A valid primary wins after an interrupted write. A missing or
corrupt primary can recover from its mirror on load. Unknown versions and
key errors stop loading. Legacy version 1 snapshots gain checksums on
first load. With both copies missing, the service can see empty state.

Mirrors track deletions too. Restore an offline backup for accidental edits,
two damaged copies, or damage to S3 bodies or DynamoDB files. There is no
transaction spanning services.

### Inspect individual services

```sh
curl -fsS http://localhost:4566/_localstack/persistence | jq '.services.ssm'
curl -fsS http://localhost:4566/_localstack/persistence |
  jq '.services | to_entries | sort_by(.value.disk_bytes) | reverse | map({service: .key, bytes: .value.disk_bytes})'
```

The `services` section lists all 20 services in the [support matrix](#persistence-support).
A service entry alone does not confirm that any data has been saved. Check
`saves` and `disk_bytes` after writing and flushing. The `snapshots` section
reports aggregate activity.

| Field | Meaning |
| --- | --- |
| `saves`, `loads` | Successful JSON snapshot writes and reads in this process |
| `save_errors`, `load_errors` | Failed snapshot writes and reads |
| `recoveries`, `mirror_repairs`, `upgrades` | Restored primaries, repaired mirrors and upgraded snapshots |
| `last_save_at`, `last_save_ms` | UTC completion time and duration of the last successful JSON write |
| `last_error`, `last_error_at` | Records the most recent failed operation (`load` or `save`) and UTC time, even after later success |
| `last_recovery_at` | Records the last successful recovery from a mirror in UTC |
| `last_snapshot_bytes` | Size of the last primary JSON file written, excluding its mirror |
| `pending` | A deferred revision is waiting to be flushed |
| `disk_bytes` | Sum of regular file sizes in the service state directory, including mirrors, S3 objects and DynamoDB databases |

Save metrics are null until the first successful write in this process.
S3 groups all buckets together. Its last write describes one bucket's
metadata. DynamoDB item operations do not count as JSON metadata writes.

Each status request scans file metadata, so polling can be expensive on
large volumes. Sizes exclude backups and symlinks, can change during a scan
and are null if a directory cannot be read. With persistence disabled,
the endpoint skips the scan and reports zero bytes.

## Strict verification in 4.20.0

Scheduled backups automatically use strict checks before publishing a
new copy or pruning older ones. For offline operations, opt in with
`--strict`. Without it, the original inventory and SHA-256 checks still
work for legacy backups and encrypted files without a key.

Use the [4.20.0 image](../README.md#install) and select
the volume to back up. Pause writers, wait for stack operations, flush
pending changes, then stop the service. Use a new backup name and an empty
restore directory. For encrypted snapshots, export the original
`LOCALSTACK_SNAPSHOT_KEY` and include the encrypted Compose override
shown in the comment.

```bash
export LOCALSTACK_IMAGE=liddletech/nimbora-community:4.20.0
compose_files=(-f docker-compose.yml)
# For encrypted data, also run the following line.
# compose_files+=(-f docker-compose.encrypted.yml)
docker compose "${compose_files[@]}" stop localstack
backup_path="/var/lib/localstack/backups/strict-$(date -u +%Y%m%dT%H%M%SZ)"
restore_dir=$(mktemp -d "$PWD/restore-XXXXXXXX")
strict_state_tool() {
  docker compose "${compose_files[@]}" run --rm --no-deps -T \
    -v "$restore_dir:/restore" --entrypoint /opt/code/localstack/.venv/bin/python \
    localstack -m localstack.state.backup "$@"
}
strict_state_tool backup --strict /var/lib/localstack/state "$backup_path"
strict_state_tool verify --strict "$backup_path"
strict_state_tool restore --strict "$backup_path" /restore/state
```

The original volume remains selected. To test the restored copy, set
`LOCALSTACK_VOLUME_DIR="$restore_dir"` in the environment before starting
Compose with the same image and encryption settings.

Strict checks require matching primary and mirror files for recognized
service snapshots, valid checksums, and the correct key for encrypted
records. Start the matching services to migrate old snapshots before using
strict mode. The tool checks S3 bodies and multipart data against their
content hashes, checks that Lambda ZIP references exist in S3 metadata,
and runs SQLite quick checks on DynamoDB databases. Strict mode also verifies
active REST deployment references, EventBridge target IDs and the order of
Step Functions history IDs. A recorded CloudFormation
operation in progress prevents strict publication or restore. Use a completed
backup for recovery. Verification never repairs the source.

When verifying a 4.19.0 backup, use the matching 4.19.0 image and the
original snapshot key. Its strict checks also validate KMS key identities
and alias targets and reconstruct Route 53 and SES configuration in isolation.
For 4.20.0 backups, use the 4.20.0 image for strict verification. It also
checks Scheduler targets, CloudWatch alarms and the metrics database,
EC2 network dependencies and Kinesis shard and record structure.
To roll back from 4.20.0 to 4.19.0, restore the backup taken **before**
the upgrade with the 4.19.0 image and original key into a fresh volume.
Keep the 4.20.0 volume separate. Changes made after the backup will be
absent from the restored volume.

A successful check cannot prove a service directory was never lost or
guarantee a single point in time across services. Keep an independent
backup and verify the restored application.

## Automatic backups and retention

Automatic backups are disabled by default. To take a full copy every hour
and keep the five most recent automatic copies, set these values before
starting Compose with the 4.20.0 image.

```sh
export PERSISTENCE=1
export PERSISTENCE_BACKUP_INTERVAL=3600
export PERSISTENCE_BACKUP_RETENTION=5
docker compose up -d --wait --force-recreate
```

The interval is in whole seconds. Zero disables the scheduler. Retention
is a positive count. The first run waits one interval after startup. Each
subsequent interval starts after the last attempt finishes. A single worker
skips empty state and retries failures on the next interval. Check progress
after LocalStack is ready.

```sh
curl -fsS http://localhost:4566/_localstack/persistence | jq '.backups'
docker compose exec localstack ls -lt /var/lib/localstack/backups/scheduled
```

The status reports the latest published name and failure count for this
process. The endpoint also reports UTC `last_success_at`, `last_failure_at` and a
[redacted error category](persistence-troubleshooting.md#backup-diagnostics-in-4200).
Successful publication clears the error category and retains the history. The directory appears on the first backup attempt. Each successful
run creates a UTC timestamped directory under
`/var/lib/localstack/backups/scheduled/` and then prunes older automatic
copies, including those from prior runs. Manual backups are left alone.
Allow space for the retained copies plus one full staging copy. Keep
separate off-volume backups in case the volume itself is lost.

The scheduler copies **only files already on disk**. It never flushes
pending mutations or changes your save strategy. The copy includes S3
bodies and DynamoDB files, so protect the backup volume even when using
JSON encryption. An upgrade can leave plaintext snapshots from services
that have not yet loaded. Keep encryption keys separately.

The worker compares file hashes before and after copying, checks snapshot
mirrors and runs SQLite quick checks on staged DynamoDB databases. It skips
publication if those checks fail. Concurrent activity can cause repeated
failures. These checks cannot guarantee a consistent point in time across
services. For a coordinated backup, pause writes, flush pending state, stop
the container and use the offline backup command above.

To restore, stop the container and use the fresh-volume instructions below,
replacing `/var/lib/localstack/backups/before-4.20.0` with the full path of
the chosen scheduled directory. Keep the same key for encrypted snapshots.

## Restore to a fresh volume

Stop LocalStack first. Select a new, unused destination directory and
retain the original volume until you have checked the restored resources.
The restore command verifies the backup before copying it. Use the image that made the backup.
For rollback to 4.19.0, select the previous image and the original encryption settings before restoring.
Writes made
since the backup remain on the original volume.

```sh
docker compose stop localstack
mkdir -m 700 restored-volume
# For a pre-upgrade backup created with 4.19.0, uncomment this line.
# export LOCALSTACK_IMAGE=liddletech/nimbora-community:4.19.0
docker compose run --rm --no-deps -T -v "$PWD/restored-volume:/restore" \
  --entrypoint /opt/code/localstack/.venv/bin/python localstack \
  -m localstack.state.backup restore /var/lib/localstack/backups/before-4.20.0 /restore/state
export LOCALSTACK_VOLUME_DIR="$PWD/restored-volume"
docker compose up -d --wait --force-recreate
```

## Measure local write cost

Run these commands in the development environment. Set TMPDIR to benchmark
a specific filesystem. Each entry contains 1 KiB of text.

```sh
export PYTHONPATH=localstack-core
python scripts/benchmark_persistence.py
python scripts/benchmark_persistence.py --entries 5000 --writes 12 --encrypted
python scripts/benchmark_persistence.py --entries 5000 --writes 12 --encrypted --deferred
```

The benchmark reports median save time, peak Python allocations during one
additional save and the duration of a single final flush in deferred mode.
Immediate saves include disk writes. Deferred saves measure the request path
only. Compare flush time separately. The script checks that the last revision
loads correctly and uses temporary files and a disposable key for encryption.

## Test upgrades, rollback and crash recovery

Run from the repository root after [building the image](../README.md#test-4210-rc1-locally).
The disabled check creates resources in Scheduler, CloudWatch, EC2, Kinesis,
Firehose, Route 53 Resolver, ACM, DynamoDB Streams and AWS Config, recreates the container with the same disposable volume and
verifies that the resources are gone. The next check enables persistence.

```sh
export LOCALSTACK_IMAGE=nimbora-community:4.21.0-rc.1
bash scripts/test_persistence_disabled.sh
bash scripts/test_persistence.sh
```

For RC.1, the required encrypted sources seed 16 services on 4.19.0,
20 on 4.20.0 and 29 on 4.21.0-beta.2. Use the
[historical workflow](UPGRADE-POLICY.md#optional-historical-checks) for other pairs.

```sh
for version in 4.19.0 4.20.0 4.21.0-beta.2; do
  docker pull "liddletech/nimbora-community:$version"
  SEED_IMAGE="liddletech/nimbora-community:$version" SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
done
```

The recovery test creates a CloudFormation stack with a schedule group, a VPC and
route table, a Kinesis stream, a CloudWatch alarm referencing that stream,
and an SSM parameter. After backup recovery the test updates the parameter
and compares physical IDs and record contents. It forces a restart, verifies
the update, deletes the stack and checks each service for leftover resources
after another restart. The test reads the restored CloudFormation export, sends a unique message to
the exported queue and forwards its body through Firehose. It compares the S3
object with the original message before and after restart.
The Resolver check updates DNS Firewall priorities and verifies the restored VPC association.
The ACM check compares the restored certificate and exported key and verifies tag updates and deletion.
The [Lambda check](lambda-persistence.md#sqs-event-source-mappings) restores a disabled SQS mapping, updates its batch size and verifies deletion.
The DynamoDB Streams check resumes after a saved sequence number and verifies the old and new images of a changed item.
The [AWS Config check](config-persistence.md) verifies recorder status, channel updates, stable rule identity, tags and deletion.
The final message is `PASS all twenty-nine services`.
The rollback count reflects the source version.

The script uses disposable Docker volumes and publishes no ports. It tests
encrypted snapshot migration, scheduled backup rotation, restore and mirror
recovery for 29 services on 4.21.0-rc.1. The plaintext test starts with six services. Each path adds any remaining
services after upgrade and checks the original data again after rollback. The [stack and log checks](stack-and-log-persistence.md)
verify restored references and deletion. The test also checks independent KMS aliases,
SSM parameters, SES templates and schedules with matching names in two accounts and two
regions. It damages a disposable backup and verifies that restore leaves the
destination available for the intact copy. The test waits for 64 concurrent SSM writes to
succeed and kills its own container while another parameter is being updated.
After restart, it checks every acknowledged value and compares the active
parameter version with the latest acknowledgement recorded outside the
snapshot. A newer version is possible if a save reached disk before the
client recorded the response. Finally, the script restores the pre-upgrade
backup into a fresh volume and reads every seeded service using the original
image. It cleans up its own containers and volumes on exit.

Run the filesystem crash tests in the development environment with
`pytest -q tests/unit/state/test_persistence_crash.py`. These tests kill
child processes before each snapshot replacement, after a deferred save and
during a scheduled backup copy. The next load uses the last published primary
and repairs a stale mirror. Deferred changes since the last flush can be lost.
An interrupted copy can leave temporary files behind. Only restore published
backup directories that pass verification. These tests cover process
termination. Host power failures are outside their scope.
