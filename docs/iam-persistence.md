# IAM persistence in 4.17.0-alpha.3

Use the [local RC.1 build](../README.md#test-4170-rc1-locally) and a
separate volume. The 4.16.0 stable image supports six other services.
IAM state is shared across regions within an AWS partition and account.

## Recreate the container

Run these commands from the repository root in one shell with port 4566 free.

```bash
export LOCALSTACK_IMAGE=nimbora-community:4.17.0-rc.1
export LOCALSTACK_VOLUME_DIR=./volume-rc/4.17.0-rc.1 PERSISTENCE=1
export SNAPSHOT_SAVE_STRATEGY=ON_REQUEST
docker compose up -d --wait localstack
iam_demo() { docker compose exec -T localstack awslocal iam "$@"; }
name="demo-$(date +%s)"
iam_demo create-user --user-name "$name" --query User.UserId --output text
iam_demo create-group --group-name "$name"
iam_demo add-user-to-group --group-name "$name" --user-name "$name"
docker compose up -d --wait --force-recreate localstack
iam_demo get-group --group-name "$name" --query 'Users[0].UserId' --output text
curl -fsS http://localhost:4566/_localstack/persistence | jq .services.iam
iam_demo remove-user-from-group --group-name "$name" --user-name "$name"
iam_demo delete-group --group-name "$name"
iam_demo delete-user --user-name "$name"
```

The two user IDs should match. IAM loads on the first IAM request. An
older volume without an IAM snapshot starts with no saved IAM resources.

## Storage and limitations

- The adapter stores users, groups, memberships, roles, trust policies,
  permissions boundaries, instance profiles and their role links. It saves
  inline policies, customer-managed policy versions, default versions,
  attachments and supported resource tags. AWS-managed policy attachments
  reference the image's built-in policies by ARN.
- User access keys are **memory-only unless snapshot encryption is enabled**.
  Configure the [32-byte key file](persistence.md#optional-json-encryption)
  before creating keys. Keep the same key for restores and backups. Without
  it, an encrypted snapshot cannot be opened. Enabling encryption later
  cannot recover keys from a previous unencrypted session.
- Use synthetic data. Names, tags and policy documents are readable on disk
  unless encrypted. Login passwords, MFA devices, SSH keys, signing certificates,
  service-specific credentials, STS sessions and last-used activity are excluded.
- The primary file is `state/iam/state.json` under the volume. Its mirror
  supports recovery. The [save strategies](persistence-configuration.md)
  and scheduled backups apply. Flush pending writes before offline backup.
  Back up the volume before upgrading. Rolling back to 4.16.0 restores
  only the services supported by that version.
