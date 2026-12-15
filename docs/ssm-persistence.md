# SSM Parameter Store persistence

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

Run these commands in the same shell. Expect the final command to print
`hello`.

```sh
ssm() { docker compose exec -T localstack awslocal ssm "$@"; }
name="/demo/restart-$(date +%s)"
ssm put-parameter --name "$name" --type String --value hello
docker compose up -d --force-recreate localstack
docker compose exec -T localstack curl -fs --retry 45 --retry-all-errors --retry-delay 1 http://localhost:4566/_localstack/health
ssm get-parameter --name "$name" --query Parameter.Value --output text
```

To remove the test parameter, run `ssm delete-parameter --name "$name"`.

## Storage and limitations

- Persistence defaults to off. Disabling it leaves existing snapshots intact.
- The SSM provider loads `/var/lib/localstack/state/ssm/parameters.json` when
  the service initializes, usually on the first SSM request. User parameters,
  versions, labels, and parameter tags are grouped by account and region.
  AWS public parameters and Secrets Manager references are excluded.
- **Treat the volume as sensitive.** Moto's SecureString encoding is reversible.
  The file is owner-only and unencrypted by default.
- By default each successful parameter mutation synchronously replaces the complete JSON
  snapshot. Write cost grows with total history.
- In ON_REQUEST mode a failed save fails the request and the in-memory change may remain.
  Check disk space and permissions before retrying. Malformed JSON in both copies or an
  unsupported format version prevents SSM from loading. Stop the container and
  restore a verified backup into a fresh volume before restarting.
- This feature covers Parameter Store only. Other SSM resources and other
  services are outside its scope.
