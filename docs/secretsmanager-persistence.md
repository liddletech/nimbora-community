# Secrets Manager persistence

See the [beta persistence guide](persistence.md) for recovery, backups, and optional JSON encryption.

**Use synthetic development secrets only.** By default, anyone who can read the volume
can recover the values, including older versions. The snapshot is owner-only
and stores text in plaintext and binary values in base64. KMS key references
do not encrypt the file.

Build the fork and select the local image in Compose. The version below is a
development label. Keep the same `LOCALSTACK_VOLUME_DIR` to retain existing
SSM, DynamoDB and S3 data.

```sh
docker build --build-arg LOCALSTACK_BUILD_VERSION=4.15.0b1 -t localstack-sm:dev .
export LOCALSTACK_IMAGE=localstack-sm:dev PERSISTENCE=1
docker compose up -d
```

## Quick restart test

Wait for `Ready.` in the container logs. Run these commands in the same shell.

```sh
sm() { docker compose exec -T localstack awslocal secretsmanager "$@"; }
name="demo/restart-$(date +%s)"
sm create-secret --name "$name" --secret-string '{"example":"first"}'
sm put-secret-value --secret-id "$name" --secret-string '{"example":"second"}'
docker compose up -d --force-recreate localstack
```

Wait for `Ready.` again. Expect `second` for the current value and `first`
for the previous one.

```sh
sm get-secret-value --secret-id "$name" --query SecretString --output text
sm get-secret-value --secret-id "$name" --version-stage AWSPREVIOUS --query SecretString --output text
```

To permanently delete only this test secret, run
`sm delete-secret --secret-id "$name" --force-delete-without-recovery`.

## Storage and limits

- Secrets Manager loads `/var/lib/localstack/state/secretsmanager/secrets.json`
  on service initialization. The default host location is
  `./volume/state/secretsmanager/secrets.json`. Use one instance per volume.
- The snapshot groups secrets by account and region. It includes ARNs,
  descriptions, versions and stages, tags, policies, rotation settings, replica
  links, and scheduled deletion dates. Restoring settings does not deploy
  rotation Lambda functions, recreate KMS keys, or schedule background jobs.
- Successful mutations synchronously replace the entire snapshot. Snapshot
  schedule settings do not change this behavior. Read-only access timestamps
  are saved with the next mutation. A failed save may leave in-memory changes.
- With persistence disabled, existing snapshots remain on disk and are ignored.
  Invalid snapshots can prevent service initialization. Stop the container
  before restoring a trusted backup.
