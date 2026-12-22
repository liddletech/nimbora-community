# CloudWatch metric alarm persistence

Starting in 4.20.0-alpha.3, enable `PERSISTENCE=1` and reuse the same
`/var/lib/localstack` volume. Use the default or v2 CloudWatch provider.
If you set `SERVICES`, include `cloudwatch` and the services that receive
alarm actions. CloudWatch Logs is a separate service.

## What survives

Each account and region retains its metric alarm definitions, dimensions,
thresholds, evaluation periods, action ARNs, enabled flags, tags, state
reasons and timestamps. Restoring an alarm does not send a notification.
Supported alarms resume evaluation after one evaluation interval. The
normal missing-data policy applies, so later evaluations can change state
even if no new data arrives. Disabling actions still allows evaluation.

The provider evaluates simple metric alarms. Saving a definition does
not add support for evaluating metric math or anomaly detection. This
snapshot excludes composite alarms, dashboards, historical metric data
and alarm history. CloudWatch uses a separate SQLite file for metrics.
Protect the volume and backups if metrics contain sensitive data.

## Recovery

The shared [save and encryption settings](persistence-configuration.md)
apply to `cloudwatch/state.json` and its mirror. Set `PERSISTENCE_KEY_FILE`
to encrypt alarm snapshots. Strict backup verification checks alarm ARNs,
states, action settings and timestamps. CloudFormation checks the name
and ARN of each restored `AWS::CloudWatch::Alarm` before stack changes.
Restore SNS topics and subscriptions with their own service state.

After [building the candidate](../README.md#test-4200-alpha3-locally),
run `bash scripts/test_persistence.sh`. The test restores a muted stack
alarm and an enabled alarm, submits a fresh metric, checks the SNS
notification in SQS, and verifies that restart does not replay it.
It also checks matching alarm names in two accounts and two regions,
deletion after recreation and rollback from a pre-upgrade backup.
