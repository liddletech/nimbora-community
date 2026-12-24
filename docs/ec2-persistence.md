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

## Routing in 4.20.0-alpha.6

- Route tables retain IDs, main mappings, explicit subnet associations
  and IPv4 or IPv6 CIDR routes to local, internet and NAT gateways.
- Internet gateways retain VPC attachments. NAT gateways retain subnet,
  creation time, connectivity type, private IP, interface ID and MAC address.
  Public NAT gateways also retain their Elastic IP and association IDs.
  Unattached VPC Elastic IP allocations survive independently.
- Network ACLs retain default and custom IDs, subnet associations and
  entries with their original directions, rule numbers, actions and filters.

This scope excludes instances, standalone interfaces, prefix list routes
and targets such as transit gateways, VPNs and VPC peering connections.
A route to a deleted gateway is omitted on recovery. These settings
describe the emulated EC2 resources and do not configure host networking.

Alpha.4 and Alpha.5 snapshots contain only the base network. On upgrade,
EC2 rebuilds local routes and default ACL entries and keeps the saved
default ACL IDs. Recreate custom routing that the older version never saved.

## Backup and recovery

The `ec2/state.json` snapshot and mirror use the shared
[save and encryption settings](persistence-configuration.md).
Set `PERSISTENCE_KEY_FILE` to encrypt network metadata. Keep the key with
your recovery materials. Strict verification rebuilds the network separately
and rejects missing parent VPCs or lost local group references. A rule
that already referenced a deleted group retains that ID without recreating it.

CloudFormation checks restored VPC, subnet and group IDs before changing a
stack, including parent VPC IDs when recorded. Alpha.6 also checks route
tables, internet and NAT gateways, network ACLs, internet gateway
attachments and subnet route table associations. Restore a consistent backup
if a dependency is missing. Earlier releases cannot restore custom routing.
Use a pre-upgrade backup for rollback.

## Local checks

After [building the candidate](../README.md#test-4200-beta1-locally), run
`bash scripts/test_persistence.sh`. The disposable test creates a network
stack, enables DNS hostnames through the EC2 API, authorizes an ingress
rule between groups and revokes default egress. It checks restored IDs and
tags, account and region isolation, tag updates, rule revocation and stack
deletion after recreation. It also restores a NAT route and custom ACL,
changes the route to an internet gateway, replaces an ingress rule,
then verifies the changes and removes the restored resources. See the [encrypted upgrade checks](CONTRIBUTING.md#release-checks).
