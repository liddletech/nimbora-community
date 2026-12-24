# Kinesis Data Streams persistence

In 4.20.0-alpha.7, run the default Node Kinesis provider with
`PERSISTENCE=1` and reuse the same `/var/lib/localstack` volume.
Keep `KINESIS_PERSISTENCE` enabled (the default). If you set `SERVICES`,
include `kinesis`. The image bundles the existing Kinesis Mock runtime
so stream operations work offline.

## What survives

Streams retain their ARN, creation time, mode, tags, retention settings,
shard IDs, hash ranges and parent links. Retained records keep their
binary data, arrival timestamps, partition keys and sequence numbers.
On save and restore, records older than the configured retention period
are removed from the snapshot in memory. Time spent offline counts.

After restart, request fresh shard iterators. Use `TRIM_HORIZON` for the
oldest retained record or `AFTER_SEQUENCE_NUMBER` with the last processed
sequence number for that shard. Read closed parent shards before their
children. Keep consumer checkpoints separately. This feature does not
resume live subscriptions or persist LocalStack resource policies.

## Storage and recovery

The shared [save strategy](persistence-configuration.md) controls
`kinesis/state.json` and its mirror. With `ON_REQUEST`, writes wait for
the backend to finish its operation and produce a fresh native checkpoint
before the gateway responds. This adds latency, particularly as record
volume grows. Use small test streams and batch writes with `PutRecords`.

The emulator uses a private plaintext working directory under container
`/tmp` and a 100 ms checkpoint interval when managed persistence is enabled.
Keep that directory separate from shared volumes. `PERSISTENCE_KEY_FILE`
encrypts the managed snapshot and mirror. If no managed snapshot exists,
the provider can import legacy numeric account JSON files from the Kinesis
state directory. These originals remain plaintext and may be included in
backups. Protect them and the entire volume. The managed snapshot takes
precedence once saved.

Strict backup verification checks account and stream identity, shard
coverage, parent references, record ordering and payload encoding.
Restore a pre-upgrade backup to roll back. Older versions cannot read
the managed Kinesis snapshot.

## Local checks

After [building the candidate](../README.md#test-4200-beta1-locally), run
`bash scripts/test_persistence.sh`. The disposable test writes a record,
splits its shard, writes individual and batched records, then restores an
encrypted backup. It checks the original records with fresh iterators,
appends another record, restarts the container and verifies deletion.
It also checks isolation in another region and account.
