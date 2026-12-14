# Persisting SSM parameters

See the [beta persistence guide](persistence.md) for recovery, backups, and optional JSON encryption.

Build the fork and select that image in Compose. The upstream image does not
include this implementation.

```sh
docker build --build-arg LOCALSTACK_BUILD_VERSION=4.15.0b1 -t localstack-ssm:dev .
export LOCALSTACK_IMAGE=localstack-ssm:dev PERSISTENCE=1
docker compose up -d
```

The build version above is a local development label. Keep both environment
variables set when recreating the container. Compose mounts `./volume` by
default. Set `LOCALSTACK_VOLUME_DIR` to use a different host directory.
Use one running instance per volume.

Once LocalStack is ready, try a new parameter and recreate the container.

```sh
docker compose exec localstack awslocal ssm put-parameter --name /demo/message --type String --value hello
docker compose down
docker compose up -d
# Wait for Ready. in the container logs.
docker compose exec localstack awslocal ssm get-parameter --name /demo/message
```

## Behavior and limitations

- Persistence defaults to off. Disabling it leaves existing snapshots intact.
- The SSM provider loads `/var/lib/localstack/state/ssm/parameters.json` when
  the service initializes, usually on the first SSM request. User parameters,
  versions, labels, and parameter tags are grouped by account and region.
  AWS public parameters and Secrets Manager references are excluded.
- **Treat the volume as sensitive.** Moto's SecureString encoding is reversible.
  The file is owner-only and unencrypted by default.
- Each successful parameter mutation synchronously replaces the complete JSON
  snapshot. Write cost grows with total history. This implementation uses fixed
  load and save behavior regardless of the snapshot strategy variables.
- If saving fails, the request fails and the in-memory change may remain.
  Check disk space and permissions before retrying. Malformed JSON in both copies or an
  unsupported format version prevents SSM from loading. Stop the container and
  restore the file from a trusted backup before restarting.
- This feature covers Parameter Store only. Other SSM resources and other
  services are outside its scope.
