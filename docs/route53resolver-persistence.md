# Route 53 Resolver DNS Firewall persistence

Starting with 4.21.0-alpha.4, enable [persistence](persistence-configuration.md)
and reuse the same volume at `/var/lib/localstack`. Include both
`route53resolver` and `ec2` if you restrict services with `SERVICES`.

The snapshot at `state/route53resolver/state.json` keeps domain lists and
their entries, rule groups, rules, priorities, VPC associations and resource
tags by account and region. The configured save strategy, optional snapshot
encryption, mirror recovery and scheduled backups apply to this snapshot.

This release restores DNS Firewall configuration only. It does not enforce
DNS filtering, restore Resolver endpoints or query logs, or migrate firewall
definitions from older images. Route 53 hosted zones and records use the
[separate Route 53 snapshot](dns-email-persistence.md).

## VPC dependencies

Create the VPC through EC2 before associating a firewall rule group.
Strict backup verification checks that each association references a VPC
in the same account and region in the EC2 snapshot. If a VPC was deleted
first, disassociate its firewall group and save the updated configuration
before retrying the backup. With manual saves, checkpoint both services.

For cleanup, disassociate the group before deleting the VPC. Delete rules
before removing their domain lists or group.

## Verify recovery

[Build Alpha.12](../README.md#test-4210-alpha12-locally) and run
`bash scripts/test_persistence.sh`. The test associates a rule group with
a CloudFormation VPC and restores an encrypted backup. It then removes a
domain, updates the priorities and tags, and verifies those changes after
a forced restart. A final container recreation verifies deletion.
