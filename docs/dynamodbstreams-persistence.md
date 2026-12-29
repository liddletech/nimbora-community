# DynamoDB Streams persistence

Available in 4.21.0-alpha.7. With the default provider, enable `PERSISTENCE=1`
and keep the entire `/var/lib/localstack` volume. If you restrict `SERVICES`,
include `dynamodb,dynamodbstreams,kinesis`. Keep Kinesis persistence enabled,
use disk-backed DynamoDB and avoid the manual snapshot strategy.

## Upgrading from versions before 4.21.0-alpha.7

**The default provider cannot reconstruct stream or shard mappings lost before
Alpha.7.** Earlier versions did not save these mappings. Even if the table
and backing Kinesis records survive, consumers may be unable to resume from
a pre-upgrade sequence number.

Before stopping the old container, pause writes and let consumers finish
processing pending records. Save any events you need to replay separately.
After upgrading, verify the stream ARN and shard IDs before resuming consumers.
If you need to create a new stream, start a new checkpoint for it. Creating
a stream does not replay earlier table changes.

The upgrade test creates a stream after upgrading. The native v2 provider
uses DynamoDB Local storage and does not use the default provider’s mapping file.

## Reading records after restart

Save the stream ARN, shard ID and last processed sequence number for each
shard. Request a fresh iterator with `AFTER_SEQUENCE_NUMBER` to resume.
Use `TRIM_HORIZON` to start at the oldest retained record. A new stream after
disable and re-enable has a new ARN. Start a new checkpoint for it.

The default provider keeps stream labels, ARNs, view types and shard ID
mappings in `dynamodbstreams/state.json`. The [Kinesis checkpoint](kinesis-persistence.md)
holds shard relationships, records and sequence numbers. Retention includes
time offline. Expired records, live iterators and Lambda consumer checkpoints
are outside this recovery path.

## Backups and deletion

Keep the [DynamoDB database and metadata](dynamodb-persistence.md), stream
snapshot and Kinesis checkpoint together. Strict backup verification checks
that each stream has matching table metadata and a backing Kinesis stream.
The three stores write separately. Stop writes before backing up. A crash
between writes may leave inconsistent state. A configured snapshot key
protects the JSON snapshots and mirrors. Protect the volume separately
because DynamoDB Local database files remain plaintext.

The default provider removes its stream when the table is deleted or
streaming is disabled. The optional `PROVIDER_OVERRIDE_DYNAMODB=v2` provider
stores streams in DynamoDB Local and can list a disabled stream after table
deletion. Keep the same provider when restoring.

## Local checks

[Build Alpha.11](../README.md#test-4210-alpha11-locally) and run
`bash scripts/test_dynamodbstreams_persistence.sh` for both providers.
The script uses separate offline volumes and replaces the container between
writes. It checks account and region isolation, the original event ID,
sequence numbers, old and new item images and deletion. Run
`bash scripts/test_persistence.sh` for encrypted backup, restore and mirror recovery.
