# EC2 network persistence

Starting in 4.20.0-alpha.4, set `PERSISTENCE=1` and reuse the same
`/var/lib/localstack` volume. If you set `SERVICES`, include `ec2`.
The [stable 4.19.0 image](../README.md#install) predates this feature.

## What survives

- VPC IDs, CIDR associations, tenancy and DNS settings.
- Subnet IDs, parent VPCs, availability zones, CIDRs and launch settings.
- Security group IDs and descriptions, ingress and egress rules, rule IDs,
  port ranges, CIDRs, group references and tags.
- Tags on VPCs, subnets and groups. A saved network replaces the generated
  defaults for that account and region. An empty egress list stays empty.

When EC2 first loads the snapshot, it reconstructs local routes, default
network ACL entries and subnet associations. Default ACL IDs survive for
CloudFormation references. Route table IDs and ACL association IDs can
change. Custom routing, internet and NAT gateways, ACL rules, instances,
network interfaces and allocated addresses are outside Alpha.4.

## Backup and recovery

The `ec2/state.json` snapshot and mirror use the shared
[save and encryption settings](persistence-configuration.md).
Set `PERSISTENCE_KEY_FILE` to encrypt network metadata. Keep the key with
your recovery materials. Strict verification rebuilds the network separately
and rejects missing parent VPCs or lost local group references. A rule
that already referenced a deleted group retains that ID without recreating it.

CloudFormation checks restored VPC, subnet and group IDs before changing a
stack, including parent VPC IDs when recorded. Restore a consistent backup
if a dependency is missing. Earlier releases cannot read this EC2 snapshot.
Use a pre-upgrade backup for rollback.

## Local checks

After [building Alpha.4](../README.md#test-4200-alpha5-locally), run
`bash scripts/test_persistence.sh`. The disposable test creates a network
stack, enables DNS hostnames through the EC2 API, authorizes an ingress
rule between groups and revokes default egress. It checks restored IDs and
tags, account and region isolation, tag updates, rule revocation and stack
deletion after recreation. See the [encrypted upgrade checks](CONTRIBUTING.md#release-checks).
