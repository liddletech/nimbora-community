# DynamoDB persistence

Follow the [build and upgrade guide](persistence.md#build-and-upgrade) first.
These examples use the published `liddletech/nimbora-community:4.20.0` image and ON_REQUEST.
Keep the same volume and encryption settings throughout the test.

```sh
export LOCALSTACK_IMAGE=liddletech/nimbora-community:4.20.0 PERSISTENCE=1
export SNAPSHOT_SAVE_STRATEGY=ON_REQUEST
docker compose up -d --wait localstack
docker compose exec -T localstack curl -fsS --max-time 10 http://localhost:4566/_localstack/health
```

## Quick restart test

After the container reports `Ready.`, choose an unused table name and run the
following in the same shell.

```sh
ddb() { docker compose exec -T localstack awslocal dynamodb "$@"; }
table="RestartExample-$(date +%s)"
ddb create-table --table-name "$table" --billing-mode PAY_PER_REQUEST \
  --attribute-definitions AttributeName=pk,AttributeType=S \
  --key-schema AttributeName=pk,KeyType=HASH --tags Key=env,Value=demo
ddb put-item --table-name "$table" --item '{"pk":{"S":"example"}}'
ddb update-time-to-live --table-name "$table" \
  --time-to-live-specification Enabled=true,AttributeName=expires
docker compose up -d --wait --force-recreate localstack
docker compose exec -T localstack curl -fsS --max-time 10 http://localhost:4566/_localstack/health
```

The item, enabled TTL on `expires`, and `env=demo` tag should all be present.

```sh
ddb get-item --table-name "$table" --key '{"pk":{"S":"example"}}'
ddb describe-time-to-live --table-name "$table"
arn=$(ddb describe-table --table-name "$table" --query Table.TableArn --output text)
ddb list-tags-of-resource --resource-arn "$arn"
```

To delete the test table, run `ddb delete-table --table-name "$table"`.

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
- This feature does not restore global table replicas, stream consumers,
  backups, or point-in-time recovery settings. TTL configuration and
  automatic expiration are separate. The latter uses `DYNAMODB_REMOVE_EXPIRED_ITEMS`.

Starting with 4.21.0-alpha.7, [DynamoDB Streams](dynamodbstreams-persistence.md)
can recover retained records through the Kinesis checkpoint.
