# Amazon Data Firehose persistence

Starting in 4.21.0-alpha.3, enable [persistence](persistence-configuration.md)
and mount the same volume at `/var/lib/localstack` across restarts. Include
both `firehose` and `s3` if you restrict services with `SERVICES`.

Direct PUT streams with one S3 or Extended S3 destination retain their name,
creation time, version, destination ID, destination configuration and tags.
The stream ARN is reconstructed from its account, region and name. A prefix
update preserves the bucket and role. Deleting a stream leaves delivered S3
objects intact.

The snapshot at `state/firehose/state.json` uses the configured save strategy,
optional snapshot encryption, mirror recovery and scheduled backups. Strict
verification checks the saved configuration before restore. S3 stores the
delivered objects separately. Snapshot encryption does not encrypt object bytes.

Kinesis sources, external destinations and in-flight records are excluded.
Restoring a stream sends no records. Recreate streams created on older
images because those versions never saved Firehose definitions.

## Verify recovery

[Build Beta.2](../README.md#test-4210-beta2-locally) and run
`bash scripts/test_persistence.sh`. The test updates a stream and its tags,
restores an encrypted backup and sends a unique message to the queue exported
by CloudFormation. The script reads the SQS message, forwards it through Firehose and
reads its bytes from S3. It checks that a restart leaves exactly one object
and that the deleted stream stays absent after container recreation.
