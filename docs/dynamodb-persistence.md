# DynamoDB persistence

See the [beta persistence guide](persistence.md) for recovery, backups, and optional JSON encryption.

Build the fork and select the resulting image before starting Compose. The
development tag below is local. If you already use a custom volume, keep the
same `LOCALSTACK_VOLUME_DIR`.

```sh
docker build --build-arg LOCALSTACK_BUILD_VERSION=4.15.0b2 -t localstack-ddb:dev .
export LOCALSTACK_IMAGE=localstack-ddb:dev PERSISTENCE=1
docker compose up -d
```

SSM and DynamoDB use the same switch. With the default Compose configuration,
the host directory is `./volume`. Keep it across container replacements and
use one running instance per volume.

## Quick check

After the container reports `Ready.`, choose an unused table name and run the
following in the same shell.

```sh
ddb() { docker compose exec -T localstack awslocal dynamodb "$@"; }
table=RestartExample
ddb create-table --table-name "$table" --billing-mode PAY_PER_REQUEST \
  --attribute-definitions AttributeName=pk,AttributeType=S \
  --key-schema AttributeName=pk,KeyType=HASH --tags Key=env,Value=demo
ddb put-item --table-name "$table" --item '{"pk":{"S":"example"}}'
ddb update-time-to-live --table-name "$table" \
  --time-to-live-specification Enabled=true,AttributeName=expires
docker compose up -d --force-recreate localstack
```

Wait for `Ready.` again. The item, enabled TTL on `expires`, and `env=demo`
tag should all be present.

```sh
ddb get-item --table-name "$table" --key '{"pk":{"S":"example"}}'
ddb describe-time-to-live --table-name "$table"
arn=$(ddb describe-table --table-name "$table" --query Table.TableArn --output text)
ddb list-tags-of-resource --resource-arn "$arn"
```

## Storage and limitations

- DynamoDB Local manages tables, indexes and items in its own database files.
  The default and v2 providers also save table definitions, including LocalStack
  table IDs, TTL settings and tags to `/var/lib/localstack/state/dynamodb/metadata.json`.
  Item writes do not rewrite this file.
- The provider loads metadata on initialization. Existing database files without
  a snapshot remain usable. Metadata already lost before upgrading cannot be recovered.
- Table, TTL and tag mutations synchronously replace the metadata file. The
  database and JSON file are separate writes. A crash or disk failure between
  them can leave them out of sync. Stop the container before copying the whole
  directory for backup. Invalid snapshots can prevent service initialization.
- Persistence defaults to off. Automatic metadata persistence is also skipped
  with `DYNAMODB_IN_MEMORY=1` or `SNAPSHOT_SAVE_STRATEGY=MANUAL`. Keep
  `DYNAMODB_SHARE_DB` off for account and region isolation.
- This feature does not restore global table replicas, stream consumers or
  records, backups, or point-in-time recovery settings. TTL configuration and
  automatic expiration are separate. The latter uses `DYNAMODB_REMOVE_EXPIRED_ITEMS`.
