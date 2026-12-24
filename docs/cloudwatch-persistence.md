# CloudWatch alarm and metric persistence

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

## Composite alarms and history in Alpha.5

Starting in 4.20.0-alpha.5, the snapshot also retains composite rules,
action settings, tags and state updates for both alarm types. All alarms
load before metric evaluation resumes. A child transition can then change
the restored parent. The existing evaluator supports simple rules such as
`ALARM("child-arn")` and OR combinations. Use full child ARNs. Missing
children leave the rule unresolved. Recovery does not expand support for
metric math, anomaly detection or dashboards.

Use `awslocal cloudwatch describe-alarm-history --alarm-name NAME` to
inspect transitions. History remains after alarm deletion and can grow
with repeated transitions. Older snapshots start with empty history.

Metric samples, dimensions, units and timestamps live in
`cloudwatch/metrics.db`. Keep this file with the alarm snapshot when
moving the volume. Strict verification checks SQLite integrity and the
sample and aggregate tables. Snapshot encryption does not encrypt SQLite.
Protect the entire volume and its backups.

## Recovery

The shared [save and encryption settings](persistence-configuration.md)
apply to `cloudwatch/state.json` and its mirror. Set `PERSISTENCE_KEY_FILE`
to encrypt alarm snapshots. Strict backup verification checks alarm ARNs,
states, action settings and timestamps. CloudFormation checks the name
and ARN of each restored `AWS::CloudWatch::Alarm` before stack changes.
Restore SNS topics and subscriptions with their own service state.

After [building the candidate](../README.md#test-4200-alpha7-locally),
run `bash scripts/test_persistence.sh`. The test restores a muted stack
alarm and an enabled alarm, submits a fresh metric, checks the SNS
notification in SQS, and verifies that restart does not replay it.
It also checks matching alarm names in two accounts and two regions,
deletion after recreation and rollback from a pre-upgrade backup.
The check also compares a historical minute of Count samples before and
after restore, then verifies a composite transition and its history.
