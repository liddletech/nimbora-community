# Route 53 and SES persistence

Starting in 4.19.0-alpha.3, set `PERSISTENCE=1` to retain Route 53 and SES
configuration in the mounted volume. Both use the configured
[save strategy](persistence-configuration.md) and support
[snapshot encryption](persistence.md#optional-json-encryption), scheduled
backups and strict restore. Earlier releases have no snapshots for these
services. Recreate any resources that lived only in memory.

## Route 53

The snapshot stores hosted zones by account and partition. It includes
zone IDs, comments, tags, VPC associations, delegation sets, record sets
and the changes needed to validate later deletions. Health checks and query
logging configurations are outside this preview. VPC associations retain
references only.

The Route 53 API works independently of local DNS publication. With
`ROUTE53_LOCAL_DNS=1`, the built-in resolver also answers simple A, AAAA
and CNAME records in public zones of the default account in the AWS
commercial partition. It loads saved zones at startup, before the first
Route 53 request. Private zones, alias targets and routing policies remain
available through the API only. The resolver uses its own TTL.

The container shares a resolver across clients. Use this option only in a
trusted test environment and choose names under a test domain you control.
Compose leaves this option off by default. Enabling it does not change
the host resolver or publish port 53 to the host.

## SES

SES v1 stores verified domain and email identities, templates, configuration
sets and their supported event destinations per account and region.
Template contents and addresses can contain sensitive data. Enable snapshot
encryption before creating them. Sent message history, receipt rules and
SES v2 changes are outside this preview.

## Run the isolated checks

[Build the preview](../README.md#test-4190-alpha3-locally), then run from
the repository root.

```sh
export LOCALSTACK_IMAGE=nimbora-community:4.19.0-alpha.3
bash scripts/test_persistence.sh
SEED_ENCRYPTED=1 bash scripts/test_persistence.sh
```

Both runs use disposable volumes and enable local DNS inside isolated
containers. They query the resolver directly, render an SES template,
restore a scheduled backup, recover damaged snapshots from mirrors,
update a record and template, and verify the updates after a forced stop.
A final restart checks deletion. The second run includes both services
in the encrypted rollback backup.
