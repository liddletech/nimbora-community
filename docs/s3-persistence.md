# S3 persistence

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

After LocalStack reports `Ready.`, run the following in the same terminal.
The generated name keeps the test separate from existing buckets.

```sh
s3local() { docker compose exec -T localstack awslocal s3 "$@"; }
bucket="restart-example-$(date +%s)"
s3local mb "s3://$bucket"
printf 'hello from S3\n' | s3local cp - "s3://$bucket/folder/message.txt"
docker compose up -d --force-recreate localstack
docker compose exec -T localstack curl -fs --retry 45 --retry-all-errors --retry-delay 1 http://localhost:4566/_localstack/health
```

Read the object from the recreated container.

```sh
s3local cp "s3://$bucket/folder/message.txt" -
```

The output should be `hello from S3`. To clean up this test bucket, run
`s3local rm "s3://$bucket/folder/message.txt"` followed by `s3local rb "s3://$bucket"`.

## Storage and limitations

- Each bucket has a directory under `/var/lib/localstack/state/s3/` in the
  container, normally `./volume/state/s3/` on the host. Use one running
  instance per volume.
- The bucket's `metadata.json` records ownership, region, settings, tags,
  object metadata, version history, delete markers and unfinished multipart
  uploads. Object keys never become filesystem paths.
- Object and part files are named by their SHA-256 digest. Identical contents
  share a file within a bucket. Metadata changes leave existing contents alone.
  The provider saves new data before atomically replacing the bucket metadata.
  It removes obsolete files after the replacement.
- S3 checks sizes and hashes when the provider initializes, usually on first
  use. A missing or damaged file can prevent S3 from loading. Stop the container
  and restore the entire snapshot directory from a trusted backup.
- With persistence off, S3 ignores saved snapshots. Re-enable it with the same
  volume to recover the saved state.

### Limits

S3 mutations are serialized and save synchronously. Metadata write cost grows
with the affected bucket's object and version count. Startup reads all stored
bytes into the normal S3 backend, which uses memory and temporary disk space.
Allow room for the working copy. A failed write can leave in-memory changes or
unreferenced files. Snapshot schedule settings do not change this behavior.

Protect the volume as sensitive data. The emulator stores object bytes in
plaintext even when a bucket has a server-side encryption configuration.
Restoring S3 settings does not restore external resources such as KMS keys,
notification destinations or replication targets.
