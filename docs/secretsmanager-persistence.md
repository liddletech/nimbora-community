# Secrets Manager persistence

**Use synthetic development secrets only.** By default, anyone who can read the volume
can recover the values, including older versions. The snapshot is owner-only
and stores text in plaintext and binary values in base64. KMS key references
do not encrypt the file.

Follow the [build and upgrade guide](persistence.md#build-and-upgrade) first.
These examples use the published `liddletech/nimbora-community:4.15.0` image and ON_REQUEST.
Keep the same volume and encryption settings throughout the test.

```sh
export LOCALSTACK_IMAGE=liddletech/nimbora-community:4.15.0 PERSISTENCE=1
export SNAPSHOT_SAVE_STRATEGY=ON_REQUEST
docker compose up -d localstack
docker compose exec -T localstack curl -fs --retry 45 --retry-all-errors --retry-delay 1 http://localhost:4566/_localstack/health
```

## Quick restart test

Wait for `Ready.` in the container logs. Run these commands in the same shell.

```sh
sm() { docker compose exec -T localstack awslocal secretsmanager "$@"; }
name="demo/restart-$(date +%s)"
sm create-secret --name "$name" --secret-string '{"example":"first"}'
sm put-secret-value --secret-id "$name" --secret-string '{"example":"second"}'
docker compose up -d --force-recreate localstack
docker compose exec -T localstack curl -fs --retry 45 --retry-all-errors --retry-delay 1 http://localhost:4566/_localstack/health
```

Expect `second` for the current value and `first`
for the previous one.

```sh
sm get-secret-value --secret-id "$name" --query SecretString --output text
sm get-secret-value --secret-id "$name" --version-stage AWSPREVIOUS --query SecretString --output text
```

To permanently delete only this test secret, run
`sm delete-secret --secret-id "$name" --force-delete-without-recovery`.

## Storage and limitations

- Secrets Manager loads `/var/lib/localstack/state/secretsmanager/secrets.json`
  on service initialization. The default host location is
  `./volume/state/secretsmanager/secrets.json`. Use one instance per volume.
- The snapshot groups secrets by account and region. It includes ARNs,
  descriptions, versions and stages, tags, policies, rotation settings, replica
  links, and scheduled deletion dates. Restoring settings does not deploy
  rotation Lambda functions, recreate KMS keys, or schedule background jobs.
- By default successful mutations synchronously replace the entire snapshot.
  Read-only access timestamps
  are saved with the next mutation. A failed save may leave in-memory changes.
- With persistence disabled, existing snapshots remain on disk and are ignored.
  Invalid snapshots can prevent service initialization. Stop the container
  before restoring a trusted backup.
