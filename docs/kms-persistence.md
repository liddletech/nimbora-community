# KMS persistence in 4.19.0-alpha.2

KMS is the fourteenth service with persistence support. Use a fresh test
volume and the [local preview image](../README.md#test-4190-alpha2-locally).
The stable Compose default remains 4.18.0.

## Enable encrypted storage

Set `PERSISTENCE=1` and provide a 32-byte raw key through
`PERSISTENCE_KEY_FILE`. The Compose overlay mounts the key read-only at
`/run/secrets/snapshot_key`. Generate it once, store it outside the volume
and repository, and keep a secure copy separately from backups.

For a new disposable installation with the gateway ports available, run
these commands from the repository root. Keep the exported paths for
subsequent launches.

```sh
export LOCALSTACK_IMAGE=nimbora-community:4.19.0-alpha.2
export LOCALSTACK_DOCKER_NAME=nimbora-kms-preview
export LOCALSTACK_VOLUME_DIR="$(mktemp -d)"
export LOCALSTACK_SNAPSHOT_KEY="$(mktemp)"
openssl rand 32 > "$LOCALSTACK_SNAPSHOT_KEY"
export COMPOSE_FILE=docker-compose.yml:docker-compose.encrypted.yml
export PERSISTENCE=1
docker compose -p kms-preview up -d
```

These temporary paths can disappear on reboot. For ongoing use, choose
durable paths and follow the [encryption guide](persistence.md#optional-json-encryption).
Never generate a new key over an existing key file.

## What survives

The encrypted snapshot at `state/kms/state.json` and its mirror retain
account and region boundaries, key IDs, aliases, policies, grants, tags,
key state, rotation settings and current and previous key material.
Import wrapping sessions are temporary. Request a fresh import token after
a restart. The configured [save strategy](persistence-configuration.md)
applies. Use `ON_REQUEST` for the crash test.

On a fresh volume without a snapshot key, KMS works in memory. Recreating
the container loses those keys. Earlier versions have no KMS snapshot to
migrate. An existing encrypted snapshot requires the original key. If KMS
fails to load, check the file mount and restore the original key before
restarting. Keep both snapshot copies intact.

## Verify recovery

Run `bash scripts/test_persistence.sh` with the preview image exported.
The script uses isolated containers, volumes and a disposable key.
It encrypts two values around an on-demand rotation and stores the
ciphertexts in an SSM SecureString and a Secrets Manager binary secret.
It explicitly calls KMS to decrypt both after strict backup restore,
mirror recovery and a forced restart. This checks persisted key references
and ciphertext compatibility. It does not change how either service
encrypts its own values.

Use `SEED_ENCRYPTED=1 bash scripts/test_persistence.sh` with the same
preview image to include KMS in the pre-upgrade backup and rollback check.
For other volumes follow the [backup guide](persistence.md). Strict
verification needs the original snapshot key and checks key identities
and alias targets. Restore into a fresh volume.
