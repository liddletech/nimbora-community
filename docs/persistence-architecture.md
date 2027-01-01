# Persistence architecture

[Operations](persistence.md) · [Configuration](persistence-configuration.md) · [Tests](persistence.md#test-upgrades-rollback-and-crash-recovery)

## From request to disk

[Provider registration](../localstack-core/localstack/services/providers.py)
checks persistence when constructing a service. The provider loads its
existing state, typically on first use, then wraps the operations that
change persisted data. The volume belongs to one running instance.

```mermaid
flowchart TD
    A[Service operation] --> B[In-memory state]
    B --> C[Service serializer]
    C --> D[JSON bytes]
    D --> E{Save strategy}
    E -->|Immediate| G[Prepare snapshot]
    E -->|Deferred| F[Latest pending revision]
    F -->|Flush| G
    G --> H[Optional AES-GCM encryption]
    H --> I[SHA-256 checksum]
    I --> J[Replace primary then mirror]
    J --> K[State directory]
    A --> L[S3 object files or DynamoDB Local databases]
    L --> K
    K --> M[Staged backup and integrity checks]
    M --> N[Publish backup]
    N --> O[Prune older scheduled copies]
```

The diagram shows data flow. The database and file writes do not share a
transaction with JSON metadata. An API error during saving can leave a
mutation in memory. A process exit can also occur after publication and
before a client receives its response.

## Ownership and storage

Paths below are relative to `/var/lib/localstack/state` in Docker. Each
JSON primary has a sibling with the suffix `.mirror`.

| Provider adapter | State path | Save boundary |
| --- | --- | --- |
| [EventBridge](../localstack-core/localstack/services/events/persistence.py) | `events/state.json` | Bus, rule, permission, target and tag mutations. Rebuild senders and schedules on startup. |
| [Step Functions](../localstack-core/localstack/services/stepfunctions/persistence.py) | `stepfunctions/state.json` | Definition, version, alias, tag and execution changes, including asynchronous completion. |
| [Route 53](../localstack-core/localstack/services/route53/persistence.py) | `route53/state.json` | Hosted zones and record changes by account and partition. Rebuild optional local DNS answers during startup. |
| [ACM](../localstack-core/localstack/services/acm/persistence.py) (4.21.0-alpha.5) | `acm/state.json` | Encrypted certificate bundles, metadata, tags and request tokens by account and region. Without a key, new certificates stay in memory. |
| [Route 53 Resolver](../localstack-core/localstack/services/route53resolver/persistence.py) (4.21.0-alpha.4) | `route53resolver/state.json` | DNS Firewall configuration and tags by account and region. Strict verification matches VPC references against the EC2 snapshot. |
| [Firehose](../localstack-core/localstack/services/firehose/persistence.py) (4.21.0-alpha.3) | `firehose/state.json` | Direct PUT stream definitions, S3 destinations and tags by account and region. Recovery starts no listeners and sends no records. |
| [Kinesis](../localstack-core/localstack/services/kinesis/persistence.py) (4.20.0-alpha.7) | `kinesis/state.json` | Native stream and shard data per account, keyed by regional stream ARN. Expired records are filtered during capture and recovery. |
| [EC2](../localstack-core/localstack/services/ec2/persistence.py) (4.20.0-alpha.4) | `ec2/state.json` | VPCs, subnets, security groups, rules and tags by account and region. Alpha.6 adds routing, gateway dependencies and network ACLs. |
| [CloudWatch](../localstack-core/localstack/services/cloudwatch/persistence.py) (4.20.0-alpha.3) | `cloudwatch/state.json` | Metric alarms, tags and state by account and region. Alpha.5 adds composite alarms and transition history. Metric samples use a separate SQLite database. |
| [Scheduler](../localstack-core/localstack/services/scheduler/persistence.py) (4.20.0-alpha.2) | `scheduler/state.json` | Group tags and schedule configuration by account and region. |
| [SES](../localstack-core/localstack/services/ses/persistence.py) | `ses/state.json` | SES v1 identities, configuration sets and templates by account and region. |
| [KMS](../localstack-core/localstack/services/kms/persistence.py) | `kms/state.json` | Encrypted only since 4.19.0-alpha.2. Restore key material, aliases, grants and rotation history. |
| [API Gateway](../localstack-core/localstack/services/apigateway/persistence.py) | `apigateway/state.json` | REST API configuration and independent deployed copies. Rebuild routing on startup. |
| [CloudFormation](../localstack-core/localstack/services/cloudformation/v2/persistence.py) | `cloudformation/state.json` | v2 stack records before and after asynchronous deployments |
| [Logs](../localstack-core/localstack/services/logs/persistence.py) | `logs/state.json` | Groups and event history across accounts and regions |
| [Lambda](../localstack-core/localstack/services/lambda_/persistence.py) | `lambda/state.json` | Regional definitions, versions and alias links. Alpha.6 stores SQS mappings with their target function and recreates workers at startup. ZIP archives use the S3 store. |
| [IAM](../localstack-core/localstack/services/iam/persistence.py) | `iam/state.json` | Identities and policy relationships by account and partition. User access keys require encryption. |
| [SSM](../localstack-core/localstack/services/ssm/persistence.py) | `ssm/parameters.json` | Parameter history and tags across account and region backends |
| [Secrets Manager](../localstack-core/localstack/services/secretsmanager/persistence.py) | `secretsmanager/secrets.json` | Secret records and versions, including rotation updates |
| [SNS](../localstack-core/localstack/services/sns/persistence.py) | `sns/topics.json` | Topics and subscriptions across regional stores |
| [SQS](../localstack-core/localstack/services/sqs/persistence.py) | `sqs/queues.json` | Queue mutations, receives and background message moves |
| [S3](../localstack-core/localstack/services/s3/persistence.py) | `s3/<bucket>/metadata.json` | One bucket at a time, alongside content-addressed object and part files |
| [DynamoDB](../localstack-core/localstack/services/dynamodb/persistence.py) | `dynamodb/metadata.json` | Table metadata alongside DynamoDB Local database files |
| [DynamoDB Streams](../localstack-core/localstack/services/dynamodbstreams/persistence.py) | `dynamodbstreams/state.json` | Stream identities and shard mappings alongside Kinesis checkpoints |
| [AWS Config](../localstack-core/localstack/services/configservice/persistence.py) | `config/state.json` | Regional recorders and status, delivery channels, rule definitions, identities and tags |
| [ECR](../localstack-core/localstack/services/ecr/persistence.py) | `ecr/state.json` | Regional repositories, tags, policies, image manifests and digests |
| [Cloud Map](../localstack-core/localstack/services/servicediscovery/persistence.py) | `servicediscovery/state.json` | HTTP namespaces, services, tags, instances, discovery revisions, custom health and recent operations |
| [AppConfig](../localstack-core/localstack/services/appconfig/persistence.py) | `appconfig/state.json` | Hosted versions, metadata, tags and deployments by account and region. Polling tokens remain in memory. |
| [Service Quotas](../localstack-core/localstack/services/servicequotas/persistence.py) | `service-quotas/state.json` | Local overrides by account, region, service and quota code. Defaults come from the current image. |

[Mutation wrappers](../localstack-core/localstack/state/persistence.py)
serialize a successful handler and its save callback under a shared lock.
Long polling, callbacks and operations that wait on other requests need
special handling to avoid blocking producers or dependent requests. The
SQS and Secrets Manager adapters provide examples.

For configurable services, `service_snapshot` selects the immediate writer
or registers a deferred writer per path. Deferred writers serialize each
mutation into immutable bytes. A newer revision replaces the pending one.
The timer starts with the first pending save. A failed flush retains the
pending revision. Manual mode skips the shutdown flush.

## Snapshot and recovery protocol

[Snapshot I/O](../localstack-core/localstack/state/snapshot_io.py) writes
a versioned JSON envelope. Plain snapshots carry a digest of the serialized
state. Encrypted snapshots carry a base64 nonce and ciphertext with the
authentication tag, plus a digest of those sealed bytes. The version, parent
directory name and file name form the authenticated context. Preserve the
directory layout when restoring encrypted data.

1. Write each replacement to a temporary file in the destination directory,
   flush it and sync the file.
2. Atomically replace the primary, then replace the mirror with identical
   bytes and sync the directory. Each rename is atomic individually.
3. On load, a valid primary wins. A stale or missing mirror is repaired.
   A missing or corrupt primary can recover from a valid mirror.
4. An unsupported version or key error stops loading. Two absent copies
   look like a fresh store. A valid legacy snapshot is upgraded immediately.

S3 writes new object files before publishing the affected bucket metadata
and removes obsolete bodies afterwards. A bucket deletion first publishes
a tombstone. DynamoDB Local manages its own database lifecycle. Preserve
the entire state directory when moving either service.

## Backups and observability

The [runtime](../localstack-core/localstack/runtime/runtime.py) starts
the [scheduler](../localstack-core/localstack/state/scheduled.py) when
persistence and a backup interval are enabled. One worker runs at a time.
The [backup tool](../localstack-core/localstack/state/backup.py) compares
file inventories and SHA-256 hashes across the original and staged copy.
Scheduled copies and offline operations with [strict verification](persistence.md#strict-verification-in-4210)
validate snapshot pairs, encrypted records, S3 bodies, Lambda package
references, REST deployment links, EventBridge target IDs, execution history
order and SQLite databases. Version 4.19.0 also checks KMS key identity
and alias targets and reconstructs Route 53 and SES configuration in isolated
backends. Version 4.20.0 reconstructs Scheduler configuration and EC2 networks
to check references. It validates CloudWatch alarms, composite rules,
history and the SQLite metrics database, plus Kinesis shards and records.
Recorded in-progress stacks block publication. Publication
precedes retention pruning. Keep offline backups for coordinated recovery
across services.

The [internal routes](../localstack-core/localstack/services/internal.py)
expose status and explicit flushes. Counters belong to the current process.
Disk usage comes from scanning regular files under each known service
directory. Never add resource identifiers, paths, secret values or
encryption keys to the response.

## Add a service

1. Identify the authoritative stores and mutation paths, including Moto
   fallbacks, read operations that mutate state and background workers.
   Decide which state can be reconstructed and which needs native files.
2. Write a failing local restart test using an isolated volume and resource
   fixtures. Cover account and region separation, deletion and persistence off.
3. Implement the provider adapter under `services/<service>/persistence.py`.
   Use `RegionalSnapshot` for compatible regional stores. Serialize stable
   data and rebuild runtime objects such as locks and indexes on load.
4. Register the adapter behind the persistence switch. Choose
   `persist_mutations` for a full checkpoint or `persist_requests` when the
   request determines the affected resource. Use deferred saves only when
   the frozen revision remains valid independently of later file changes.
5. Register the service in the snapshot metrics list. Pass an explicit
   service name for nested paths as S3 does. Test interrupted writes,
   upgrades, encryption, backup, restore and rollback with existing formats.
6. Update both support matrices and add service-specific limitations and
   a restart example. See the [unit tests](../tests/unit/state) and
   [container recovery test](../tests/bootstrap/test_persistence_recovery.py).
