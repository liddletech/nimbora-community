# Lambda persistence in 4.18.0

Use the [4.18.0 image](../README.md#test-4180-locally) with
`PERSISTENCE=1` and the same volume each time. If you restrict services,
enable Lambda, S3 and IAM. Keep STS and Logs available for invocation.
Use synthetic data and a trusted Docker daemon.

## Verify a restart

From the repository root, run the following after pulling the image.

```bash
export LOCALSTACK_IMAGE=liddletech/nimbora-community:4.18.0
bash scripts/test_lambda_persistence.sh
```

The test uses a temporary volume and network, publishes no ports and mounts
the Docker socket to launch the Python 3.12 runtime. Socket access gives the
container control of the Docker host. Use only a trusted build. The runtime
image may need to be pulled from public ECR.

The first container creates an IAM role, publishes a function version,
assigns the `live` alias and changes the code and environment on `$LATEST`.
The second checks the role ARN, tags and alias policy, then invokes both
versions. The third confirms the function stayed deleted.

```text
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
- The first Lambda request loads the definitions and starts runtime preparation.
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
catalog, function URLs, event source mappings, signing configurations,
provisioned concurrency, running containers and pending invocations are
outside this milestone. [CloudWatch log history](stack-and-log-persistence.md)
persists separately in 4.18.0.
