# CloudFormation and CloudWatch Logs persistence

Nimbora-Community 4.17.0 introduced support for both services in the
[persistence framework](persistence.md). Set `PERSISTENCE=1` and keep the
same volume across container replacements. Use one running instance per
volume. The default CloudFormation v2 engine supports this feature.
If you set `SERVICES`, include the services that own your stack resources.

## Verify a restart

After [building the image](../README.md#test-4200-alpha5-locally), run these
commands from the repository root. Both tests use temporary volumes.

```bash
export LOCALSTACK_IMAGE=nimbora-community:4.20.0-alpha.5
unset SEED_IMAGE ALPHA_IMAGE SEED_ENCRYPTED EXPECTED_RUNTIME_VERSION
bash scripts/test_persistence.sh
```

The offline test creates a stack with an SSM parameter, an SQS queue and a log group.
It recovers damaged snapshots, verifies the original stack ID, logical
and physical IDs, template, tags, masked parameter, export, output and
event history, then updates the parameter. After another restart it
simulates a missing parameter and checks that deletion stops before
touching the queue. It repairs the fixture, deletes the stack and verifies
that none of the three resources returns on restart. It also checks log retention,
tags, event IDs, appended events and deletion.

To test actual Lambda log delivery on a trusted Docker host, run the
[Lambda invocation test](lambda-persistence.md#verify-a-restart). It mounts
the Docker socket to start the Python runtime.

```bash
bash scripts/test_lambda_persistence.sh
```

Inspect a running Compose instance after making requests to both services.

```bash
curl -fsS http://localhost:4566/_localstack/persistence |
  jq '.services | {cloudformation, logs}'
```

## CloudFormation

Stack records in `state/cloudformation/state.json` are scoped by account and
region. Each stack retains its templates, parameters, tags, events, outputs,
exports, termination protection setting and resource mappings. The backing
services own the actual resources. Restore the entire volume together.

- The provider checkpoints stack creation, update, deletion and change set
  execution before the worker starts and when it finishes. Completed and
  failed states survive restart. Deleted stacks retain history by stack ID
  and no longer expose exports.
- A recorded in-progress operation becomes a failed stack on load. Startup
  never replays the deployment. Further changes to that interrupted stack
  are blocked. Recover from a consistent backup taken before the operation.
- Before modifying a restored stack, the provider checks SSM parameter names,
  SQS queue URLs and exact log group names against the local services. Missing resources or a changed
  queue URL stop the operation. Check the service configuration and restore
  the matching backup. A replacement with the same name or URL cannot be
  distinguished from the original by these checks.
- The verified resource types are `AWS::SSM::Parameter`, `AWS::SQS::Queue`
  and `AWS::Logs::LogGroup`. Starting in 4.19.0-beta.1, the provider also
  checks the ID and ARN of `AWS::KMS::Key` and the target of `AWS::KMS::Alias`.
  Enable [encrypted KMS persistence](kms-persistence.md) for these stacks.
  If an alias has moved to a different key, restore its original target
  before retrying the operation. The test checks that deletion stops before
  scheduling the original key for deletion, then restores the alias and retries.
  In the 4.20.0 prereleases, Alpha.2 adds checks for [Scheduler](scheduler-persistence.md)
  group and schedule ARNs and the target ARN. Alpha.3 checks the name and ARN
  of each [CloudWatch metric alarm](cloudwatch-persistence.md).
  Alpha.4 verifies the IDs of [EC2](ec2-persistence.md) VPCs, subnets and security groups,
  including saved parent VPC references.
  Other types may retain metadata without a matching persisted resource.
  Pending change sets, StackSets, standalone macros and the legacy engine
  are outside this release. Create a new change set after restarting.

## CloudWatch Logs

The snapshot in `state/logs/state.json` retains groups, streams, tags,
retention settings, KMS key references, event IDs, messages, timestamps,
ingestion times, byte counts and sequence tokens. Restored events are
loaded directly into streams without forwarding them to subscribers.
Subscription filters, metric filters, queries and export tasks are excluded.
Retaining a retention setting does not add a new expiration scheduler.

## Security and recovery

Use synthetic values. `NoEcho` masks parameter values in stack descriptions.
Templates, resolved properties, outputs and log messages can still contain
sensitive data. Enable [JSON encryption](persistence.md#optional-json-encryption)
before writing data, protect the volume and backups, and keep the key available
for restores. A KMS key reference on a log group does not encrypt the volume.

Both snapshots use the configured [save strategy](persistence-configuration.md).
For immediate writes use `ON_REQUEST`. Each log mutation rewrites the log
snapshot, so large histories increase save time. Before taking a coordinated
backup, wait for stack operations to finish, stop new writes and flush pending
changes. Scheduled backups copy the files already on disk and may capture
different stages of an active deployment.
