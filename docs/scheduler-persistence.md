# EventBridge Scheduler persistence

Available in 4.20.0-alpha.2. Set `PERSISTENCE=1` and reuse the same
`/var/lib/localstack` volume. If you restrict services with `SERVICES`,
include `scheduler`. The `events` service covers EventBridge rules and
buses separately.

## What survives

- Custom groups, group tags and schedules in named and default groups.
- Rate, cron and one-time expressions, time zones, start and end dates,
  flexible windows, enabled or disabled state and timestamps.
- Target configuration including input, role ARN, retry policy and dead-letter
  settings as stored by the provider.

Restoring configuration does not invoke targets or replay missed runs.
Target ARNs are references. Restore the backing resources and roles separately
if you need them. The snapshot does not add a scheduling engine or delivery history.

CloudFormation checks the saved group and schedule ARNs and the schedule's
target ARN before modifying a restored stack. If a reference is missing or
changed, restore a consistent backup before retrying. Existing provider
limitations on resource updates still apply.

## Storage and recovery

The `scheduler/state.json` snapshot and its mirror use the shared
[save strategy and encryption settings](persistence-configuration.md).
Target inputs can contain sensitive data. Set `PERSISTENCE_KEY_FILE` to
encrypt the snapshot and retain the same key for recovery. A schedule's
`KmsKeyArn` does not select the local snapshot key.

The persistence endpoint lists `scheduler` separately. Strict backup
verification reconstructs groups in isolation and checks schedule identity
and target fields. Take an offline backup before upgrading. Earlier versions
cannot recover Scheduler configuration from this snapshot.

## Verify locally

After [building the candidate](../README.md#test-4200-alpha5-locally), run
`bash scripts/test_persistence.sh`. The disposable test uses a disabled
CloudFormation schedule targeting an SQS queue, exercises matching schedule
names in two accounts and regions, restores a scheduled backup, updates
schedules and verifies deletion after recreation. See the
[upgrade checks](CONTRIBUTING.md#release-checks) for encrypted rollback.
