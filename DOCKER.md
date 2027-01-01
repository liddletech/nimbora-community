# Nimbora-Community

Run AWS-compatible services locally for development, integration tests and CI.
LiddleTech maintains Nimbora-Community as an independent fork of
[LocalStack Community Edition 4.14.0](https://github.com/localstack/localstack/tree/v4.14.0).

**Image** `liddletech/nimbora-community` · **Platform** Linux AMD64 · **Gateway** port 4566

## Start with persistence enabled

This example binds the gateway to your machine and stores data in a named
Docker volume. Use a free host port if another instance already uses 4566.

```bash
docker pull liddletech/nimbora-community:latest
docker run -d --name nimbora-demo \
  -p 127.0.0.1:4566:4566 \
  -e PERSISTENCE=1 \
  -v nimbora-demo-data:/var/lib/localstack \
  liddletech/nimbora-community:latest

curl -fsS --retry 30 --retry-all-errors --retry-delay 1 --max-time 5 \
  http://127.0.0.1:4566/_localstack/health
```

## Try a restart

The image includes `awslocal`. Store a sample SSM parameter, restart the
container, and read it back. `awslocal` may display a deprecation
warning before continuing. The final command should print `hello`.

```bash
docker exec nimbora-demo awslocal ssm put-parameter \
  --name /demo/message --type String --value hello --overwrite
docker restart nimbora-demo
curl -fsS --retry 30 --retry-all-errors --retry-delay 1 --max-time 5 \
  http://127.0.0.1:4566/_localstack/health
docker exec nimbora-demo awslocal ssm get-parameter \
  --name /demo/message --query Parameter.Value --output text
```

To remove the demo container and keep the volume, run
`docker rm -f nimbora-demo`. Run the first example again with the same
volume to reuse the stored data.

## What persists

Persistence is opt-in. With `PERSISTENCE=1`, supported state includes
SSM parameters, DynamoDB tables and items, S3 buckets and objects,
Secrets Manager secrets, SQS queues and messages, and SNS topics and
subscriptions. Version 4.17.0 adds IAM identities and policies, Lambda
functions and code, CloudFormation v2 stacks and CloudWatch Logs groups,
streams and events.

Version 4.18.0 also persists EventBridge rules and targets, Step
Functions Standard execution history and API Gateway REST deployments.
Interrupted executions are marked aborted on recovery.

The 4.19.0 release line brings the total to 16 services. Route 53 retains
hosted zones and records. SES v1 retains verified identities, templates and
configuration sets. KMS retains keys, aliases, policies, grants and rotation
history only when snapshot encryption is enabled. The example above keeps
KMS keys in memory.

EventBridge Scheduler saves groups and
schedule configuration without replaying missed runs. CloudWatch retains
alarms, history and metric samples. EC2 restores VPC networking, including
routes, gateways and network ACLs. Kinesis preserves stream settings, shards
and retained records. Request fresh shard iterators after restarting.

To retain KMS keys and ACM certificates, mount a file containing 32 random bytes read-only and
set `PERSISTENCE_KEY_FILE` to its path inside the container. Keep the original
file separate from the volume and backups. See the [encryption guide](https://github.com/liddletech/nimbora-community/blob/main/docs/persistence.md#optional-json-encryption).
Local Route 53 answers are opt-in with `ROUTE53_LOCAL_DNS=1` for simple public
A, AAAA and CNAME records in the default account.

Use one running container per volume and synthetic test data. Enable
snapshot encryption to retain IAM access keys. Protect Lambda deployment
packages and backups with encrypted storage.
Optional JSON encryption leaves S3 object bodies, DynamoDB database files,
CloudWatch metrics and Kinesis working files outside its coverage.

See the [persistence guide](https://github.com/liddletech/nimbora-community/blob/main/docs/persistence.md)
for service limitations, save strategies, backups, restore and upgrade instructions.

Starting with 4.21, review the [upgrade policy](https://github.com/liddletech/nimbora-community/blob/main/docs/UPGRADE-POLICY.md)
before changing minor versions. Move historical prereleases to their matching
stable release first. Keep the original volume for rollback.

## New in 4.21.0

Persistence now covers [29 services](https://github.com/liddletech/nimbora-community/blob/main/docs/persistence.md#new-in-4210).
The nine additions are Firehose, Route 53 Resolver DNS Firewall, ACM,
DynamoDB Streams, AWS Config, private ECR, Cloud Map, AppConfig and Service Quotas.
ACM needs a snapshot key. ECR stores repository metadata and image manifests only.
DNS Firewall settings and quota overrides do not enforce traffic or service limits.

Before stopping an older container, review the migration steps for
[AWS Config](https://github.com/liddletech/nimbora-community/blob/main/docs/config-persistence.md#upgrades-and-backups)
and [DynamoDB Streams](https://github.com/liddletech/nimbora-community/blob/main/docs/dynamodbstreams-persistence.md#upgrading-from-versions-before-4210-alpha7).

## Choose a tag

- `latest` follows the current stable release. Pull it before starting a new
  container to refresh the local cache. Existing containers use their original
  image until you recreate them.
- Pin a [versioned tag](https://hub.docker.com/r/liddletech/nimbora-community/tags)
  such as `liddletech/nimbora-community:4.21.0` for repeatable builds. Back up your volume before upgrading.
- Test alpha, beta and RC images with separate volumes.

[Source and Compose setup](https://github.com/liddletech/nimbora-community) ·
[Releases](https://github.com/liddletech/nimbora-community/releases) ·
[Report an issue](https://github.com/liddletech/nimbora-community/issues)
