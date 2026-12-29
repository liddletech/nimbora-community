# Private ECR repository persistence

Available from 4.21.0-alpha.9. Set `PERSISTENCE=1` and mount the same volume
at `/var/lib/localstack` when replacing the container. If you limit `SERVICES`,
include `ecr`. Include `cloudformation` for stack operations.

## Supported operations

| Resource | ECR operations |
| --- | --- |
| Repositories | CreateRepository, DescribeRepositories, DeleteRepository |
| Settings | PutImageTagMutability, PutImageScanningConfiguration |
| Policies | SetRepositoryPolicy, GetRepositoryPolicy, DeleteRepositoryPolicy, PutLifecyclePolicy, GetLifecyclePolicy, DeleteLifecyclePolicy |
| Tags | TagResource, ListTagsForResource, UntagResource |
| Image metadata | PutImage, ListImages, DescribeImages, BatchGetImage, BatchDeleteImage |

Each account and region has separate repositories. The snapshot preserves
creation times, encryption settings, policy text, tags, image manifests,
media types, digests and push times. The local backend assigns digests that
can differ from those produced by a Docker registry.

Repository URIs are identifiers. There is no Docker login, layer storage,
push, pull, vulnerability scanning, lifecycle expiration or cross-account
registry access. Treat policies and scanning settings as configuration data.

New `AWS::ECR::Repository` resources create local repositories. `Ref` returns
the name and `Fn::GetAtt` exposes `Arn` and `RepositoryUri`. Delete images
before deleting the stack. In-place CloudFormation updates are unsupported.
Stacks created by older builds retain their placeholder URI. Recreate those
resources to use the new backend.

## Recovery

The state directory contains `ecr/state.json` and its mirror. Both follow the
[configured save and encryption settings](persistence-configuration.md).
Use a snapshot key if manifests or policies contain sensitive metadata.
Strict backup verification reconstructs the repositories in isolation.
Keep the original volume for rollback to a version without ECR.

[Build Alpha.10](../README.md#test-4210-alpha10-locally), then run from the repository root.

```bash
export LOCALSTACK_IMAGE=nimbora-community:4.21.0-alpha.10
bash scripts/test_persistence_disabled.sh
bash scripts/test_persistence.sh
```

Look for `PASS ECR repository` during upgrade, recovery, restart and deletion,
then `PASS all twenty-seven services`. The encrypted Alpha.8 upgrade starts
with 25 services and creates the repository on Alpha.9.
