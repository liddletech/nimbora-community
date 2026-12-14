# Persistence in 4.15.0-beta.1

This fork supports [SSM Parameter Store](ssm-persistence.md),
[DynamoDB](dynamodb-persistence.md), [S3](s3-persistence.md),
[Secrets Manager](secretsmanager-persistence.md), and [SQS and SNS](messaging-persistence.md).
The service guides describe what survives a restart. Use one running instance
per volume and synthetic development data. Persistence defaults to off.

## Build and upgrade

Run these commands from the repository root. The Python build label for
4.15.0-beta.1 is 4.15.0b1. Keep your existing LOCALSTACK_VOLUME_DIR setting
(default ./volume) when upgrading.

```sh
docker build --build-arg LOCALSTACK_BUILD_VERSION=4.15.0b1 -t localstack:4.15.0-beta.1 .
export LOCALSTACK_IMAGE=localstack:4.15.0-beta.1 PERSISTENCE=1
```

**Before starting the beta on an existing volume**, stop the previous
container and take an offline backup. Skip this step for a fresh volume.
The helper runs the selected image without starting the emulator.

```sh
docker compose stop localstack
state_tool() {
  docker compose run --rm --no-deps -T --entrypoint /opt/code/localstack/.venv/bin/python \
    localstack -m localstack.state.backup "$@"
}
state_tool backup /var/lib/localstack/state /var/lib/localstack/backups/before-beta
state_tool verify /var/lib/localstack/backups/before-beta
```

Use a fresh backup name each time. Copy the entire backup directory to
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
bodies and native DynamoDB database files remain outside this encryption.
Use encrypted storage for the whole volume and backups. Losing the key makes
encrypted snapshots unreadable. To roll back to alpha, restore the pre-beta
backup into a fresh volume.

## Start and monitor

```sh
docker compose up -d --force-recreate
# After LocalStack is ready
curl -fsS http://localhost:4566/_localstack/persistence
```

The endpoint reports whether persistence is enabled and a key path is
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
transaction spanning services. JSON saves remain synchronous in this beta.

## Restore to a fresh volume

Stop LocalStack first. Select a new, unused destination directory and
retain the original volume until you have checked the restored resources.
The restore command verifies the backup before copying it.

```sh
docker compose stop localstack
mkdir -m 700 restored-volume
docker compose run --rm --no-deps -T -v "$PWD/restored-volume:/restore" \
  --entrypoint /opt/code/localstack/.venv/bin/python localstack \
  -m localstack.state.backup restore /var/lib/localstack/backups/before-beta /restore/state
export LOCALSTACK_VOLUME_DIR="$PWD/restored-volume"
docker compose up -d --force-recreate
```

## Measure local write cost

Run `PYTHONPATH=localstack-core python scripts/benchmark_persistence.py` in
the development environment. It measures median save time over 15 writes
and peak Python allocations for one additional save. Set TMPDIR to benchmark
a specific filesystem. Each entry contains 1 KiB of text.
