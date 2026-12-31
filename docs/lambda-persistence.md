# Lambda persistence

Use the [4.20.0 image](../README.md#install) with
`PERSISTENCE=1` and the same volume each time. If you restrict services,
enable Lambda, S3 and IAM. Keep STS and Logs available for invocation.
Use synthetic data and a trusted Docker daemon.

## SQS event source mappings

Starting in 4.21.0-alpha.6, Lambda saves SQS mapping UUIDs, source and
target ARNs, filters, batch size and window, response settings, tags and
enabled state with the target function. The Lambda snapshot uses the
[configured save strategy](persistence-configuration.md) and optional JSON
encryption. Enable SQS as well as the services above. Restore the queue,
role, deployment archive and function together. Earlier images did not
save mappings, so recreate them once after upgrading.

On startup, Lambda prepares the saved versions and reconnects each enabled
mapping to its queue after the target is active. A disabled mapping remains
idle until enabled. Poller threads and in-flight invocations are excluded.
SQS can redeliver messages, so keep handlers idempotent. Only restore trusted
volumes since queued messages can trigger code before any Lambda API call.

## Verify a restart

From the repository root, [build Beta.2](../README.md#test-4210-beta2-locally) and run

```bash
export LOCALSTACK_IMAGE=nimbora-community:4.21.0-beta.2
bash scripts/test_lambda_persistence.sh
```

The test uses a temporary volume and network, publishes no ports and mounts
the Docker socket to launch the Python 3.12 runtime. Socket access gives the
container control of the Docker host. Use only a trusted build. The runtime
image may need to be pulled from public ECR.

The first container creates an IAM role, publishes a function version,
assigns the `live` alias and changes the code and environment on `$LATEST`.
The second reads the restored CloudFormation queue URL, sends a fresh
message before calling Lambda, checks the enabled mapping against the queue ARN,
checks delivery to the alias, verifies filtering and confirms a disabled
queue still holds its message. It also checks the role ARN, tags and alias
policy and invokes both versions. The third confirms deletion.

```text
PASS restored SQS delivery to alias and disabled queue
PASS restored Lambda logs
PASS invocation live ['first', 'original']
PASS invocation $LATEST ['second', 'updated']
PASS region isolation and version numbering
PASS deletion after recreation
```

For a separate offline test of encrypted snapshots, scheduled backups,
mirror recovery and rollback, follow the [workflow recovery checks](workflow-persistence.md#test-recovery).
It downloads the restored ZIP through the local gateway without executing it.

## What survives

- Lambda stores function definitions by account and region in
  `state/lambda/state.json`. This includes runtime, handler, memory, timeout,
  environment variables, execution role ARN, published versions, aliases,
  resource policies, tags and reserved concurrency.
- ZIP packages, including copies of deployments supplied through S3, live
  in the internal S3 bucket for the region. Keep the whole state volume
  together. Restoring only the Lambda JSON leaves references without code.
- Alpha.6 starts runtime preparation at startup when a Lambda snapshot exists.
  Stable 4.20.0 starts preparation on the first Lambda request.
  Wait for the function and its published versions to become active before
  invoking them. A restart can change revision IDs. Read the current revision
  before a conditional update.
- [IAM](iam-persistence.md) restores roles separately. Restoring a function
  does not create a missing role. An image-based function retains its image
  reference and still needs access to the image.

## Security and limits

Environment values appear in plaintext unless you configure
[JSON encryption](persistence.md#optional-json-encryption). The encryption
key does not protect S3 object bodies, including the deployment ZIP.
Use encrypted storage for the volume and backups. Treat restored code as
executable and restore only trusted backups.

Use `ON_REQUEST` for immediate metadata saves. With other
[save strategies](persistence-configuration.md), flush pending changes
before backup. Stop writes during backups that need a consistent view of
S3, IAM and Lambda.

Host-mounted hot reload functions and capacity provider functions are
excluded. Attached layer references are kept, but the standalone layer
catalog, function URLs, non-SQS event source mappings, signing configurations,
provisioned concurrency, running containers and pending invocations are
outside this milestone. [CloudWatch log history](stack-and-log-persistence.md)
persists separately in 4.20.0.
