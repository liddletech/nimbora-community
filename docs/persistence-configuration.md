# Persistence configuration

[Quickstart](../README.md#quickstart) · [Operations](persistence.md) · [Troubleshooting](persistence-troubleshooting.md)

Since 4.19.0-alpha.2, [KMS](kms-persistence.md) uses the same save strategies
and requires both persistence and a snapshot key to retain keys.
Starting with 4.21.0-alpha.5, [ACM](acm-persistence.md) also requires a snapshot key. The configured save strategy applies to the entire certificate bundle.

## Configure Compose

Pull the [4.20.0 image](../README.md#install) first. From the
repository root, copy the example once for a fresh installation.

```sh
cp -n .env.example .env
docker compose config --images
docker compose config --format json | jq '.services.localstack.environment | {PERSISTENCE, SNAPSHOT_SAVE_STRATEGY, SNAPSHOT_FLUSH_INTERVAL, PERSISTENCE_BACKUP_INTERVAL, PERSISTENCE_BACKUP_RETENTION}'
```

The example enables persistence and selects `liddletech/nimbora-community:4.20.0`.
If a file already exists, merge the values you need. Exported shell
variables override `.env`. Keep the file local. Inspect the resolved image
and volume before recreating an existing instance.

## Settings and defaults

The defaults below apply without the example file or shell overrides.

| Variable | Default | How it works |
| --- | --- | --- |
| `LOCALSTACK_IMAGE` | `liddletech/nimbora-community:4.20.0` | Override to test a local image. |
| `LOCALSTACK_VOLUME_DIR` | `./volume` | Host directory mounted at `/var/lib/localstack`. Keep it across recreations. |
| `LOCALSTACK_DOCKER_NAME` | `nimbora-community` | Compose container name. Changing it leaves the port mappings unchanged. |
| `DISABLE_EVENTS` | `1` | Disable built-in event reporting. Other network requests can still occur. |
| `PERSISTENCE` | `0` | Set to `1` to load and save state. Disabling it leaves existing files in place. |
| `SNAPSHOT_SAVE_STRATEGY` | `ON_REQUEST` | Selects when configurable services write pending JSON snapshots. |
| `SNAPSHOT_FLUSH_INTERVAL` | `15` | Positive whole seconds from the first pending change in SCHEDULED mode. |
| `PERSISTENCE_BACKUP_INTERVAL` | `0` | Whole seconds between full backup attempts. Zero disables scheduling. Requires persistence. |
| `PERSISTENCE_BACKUP_RETENTION` | `5` | Positive number of automatic copies to retain. Rotation follows a successful backup. |
| `LOCALSTACK_SNAPSHOT_KEY` | Unset | Host path to the key file for the encrypted Compose overlay. |
| `PERSISTENCE_KEY_FILE` | Unset | Path inside the container. The overlay sets `/run/secrets/snapshot_key`. |
| `ROUTE53_LOCAL_DNS` | `0` | Starting in 4.19.0-alpha.3 with persistence enabled, set to `1` to [publish simple public records locally](dns-email-persistence.md). |
| `COMPOSE_FILE` | Compose discovery | Use `docker-compose.yml:docker-compose.encrypted.yml` on Linux/macOS to mount the key. |

The base Compose file only forwards its listed runtime variables. Use the
[encryption instructions](persistence.md#optional-json-encryption) before
enabling the overlay. Store the 32 raw key bytes outside the repository and
data volume. Keep a secure copy of the key. Encryption applies to JSON
snapshots and mirrors. S3 bodies, DynamoDB files and old plaintext backups
still need protected storage.

## Choose a durability policy

| Strategy | Disk write | Risk on termination |
| --- | --- | --- |
| `ON_REQUEST` | Before the mutation returns successfully | A write interrupted before the response may still appear after restart. |
| `SCHEDULED` | After the interval or during graceful shutdown | Unflushed changes can disappear on a crash. Failed writes retry at the next interval. |
| `ON_SHUTDOWN` | During graceful shutdown | A forced stop can lose every change since the last flush. |
| `MANUAL` | Only on an explicit flush | A normal stop also discards unflushed changes. |

These options apply to SSM, Secrets Manager, SQS and SNS, plus [IAM](iam-persistence.md), [Lambda](lambda-persistence.md) and [CloudFormation and Logs](stack-and-log-persistence.md). They also cover [EventBridge, Step Functions and API Gateway](workflow-persistence.md).
They cover [KMS](kms-persistence.md) with a snapshot key, [Route 53 and SES](dns-email-persistence.md),
[Scheduler](scheduler-persistence.md), [CloudWatch alarms and history](cloudwatch-persistence.md),
[EC2 networking](ec2-persistence.md) and [Kinesis](kinesis-persistence.md) with `KINESIS_PERSISTENCE` enabled.
Starting with 4.21.0-alpha.3, these options also cover [Firehose](firehose-persistence.md) Direct PUT streams with S3 destinations.
Alpha.4 extends the same options to [Route 53 Resolver DNS Firewall](route53resolver-persistence.md).
Alpha.12 adds [Service Quotas](servicequotas-persistence.md) local overrides.
Alpha.11 adds [AppConfig](appconfig-persistence.md) hosted configuration and deployments.
Alpha.10 adds [Cloud Map](servicediscovery-persistence.md) HTTP service discovery.
Alpha.9 adds [ECR](ecr-persistence.md) repository and image metadata.
Alpha.8 adds [AWS Config](config-persistence.md) recorders, delivery channels and rules.
CloudWatch metric samples use a separate unencrypted SQLite file. S3 saves
synchronously. DynamoDB Local manages its own database and normally writes
metadata synchronously. Avoid MANUAL when relying on DynamoDB persistence.
It uses a temporary database location and skips automatic metadata storage.
The default [DynamoDB Streams](dynamodbstreams-persistence.md) provider also requires persistent Kinesis storage.

To batch writes every five seconds and retain three hourly backups, edit
these lines in `.env` with persistence enabled.

```dotenv
SNAPSHOT_SAVE_STRATEGY=SCHEDULED
SNAPSHOT_FLUSH_INTERVAL=5
PERSISTENCE_BACKUP_INTERVAL=3600
PERSISTENCE_BACKUP_RETENTION=3
```

Pause writers and flush any current deferred changes before applying settings.
For deferred saves, verify that `failed` and `pending` are empty
before recreating the container.

```sh
curl -fsS -X POST http://localhost:4566/_localstack/persistence/flush
curl -fsS http://localhost:4566/_localstack/persistence | jq .pending
```

```sh
docker compose up -d --wait --force-recreate localstack
docker compose exec -T localstack curl -fsS --max-time 10 http://localhost:4566/_localstack/health
curl -fsS http://localhost:4566/_localstack/persistence |
  jq '{enabled, save_strategy, flush_interval, key_configured, backups}'
```

An automatic backup copies committed files without forcing a flush.
Allow space for an additional full copy during rotation. See
[backup and restore](persistence.md#automatic-backups-and-retention).
