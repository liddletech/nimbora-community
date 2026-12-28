import json

import pytest

from localstack.services.route53resolver.models import Route53ResolverStore
from localstack.services.stores import AccountRegionBundle
from localstack.state.snapshot_io import SnapshotCorrupt
from localstack.utils.aws import arns


@pytest.fixture
def firewall(state_account_id, state_region_name):
    identity = state_account_id, state_region_name
    store = AccountRegionBundle("route53resolver", Route53ResolverStore)[state_account_id][
        state_region_name
    ]
    store.firewall_domain_lists["domains"] = {
        "Id": "domains",
        "Arn": arns.route53_resolver_firewall_domain_list_arn("domains", *identity),
        "DomainCount": 1,
        "ManagedOwnerName": state_account_id,
        "Name": "domains",
    }
    store.firewall_domains["domains"] = ["example.test"]
    store.firewall_rule_groups["group"] = {
        "Id": "group",
        "Arn": arns.route53_resolver_firewall_rule_group_arn("group", *identity),
        "RuleCount": 1,
        "OwnerId": state_account_id,
        "Name": "group",
    }
    store.firewall_rules["group"] = {
        "domains": {
            "FirewallRuleGroupId": "group",
            "FirewallDomainListId": "domains",
            "Action": "ALLOW",
            "Priority": 10,
            "Name": "rule",
        }
    }
    store.firewall_rule_group_associations["link"] = {
        "Id": "link",
        "Arn": arns.route53_resolver_firewall_rule_group_associations_arn("link", *identity),
        "VpcId": "vpc-12345678",
        "Priority": 200,
        "FirewallRuleGroupId": "group",
        "Name": "link",
    }
    return store


def test_round_trip(firewall, state_account_id, state_region_name):
    from localstack.services.route53resolver.persistence import dump_store, load_store

    restored = AccountRegionBundle("route53resolver", Route53ResolverStore)[state_account_id][
        state_region_name
    ]
    load_store(restored, json.loads(json.dumps(dump_store(firewall))))
    assert restored.get_firewall_domain("domains") == ["example.test"]
    assert restored.get_firewall_rule("group", "domains")["Priority"] == 10
    assert restored.get_firewall_rule_group_association("link")["VpcId"] == "vpc-12345678"


@pytest.mark.parametrize("invalid", ["owner", "group", "list", "priority", "domain"])
def test_invalid_graph(firewall, invalid):
    from localstack.services.route53resolver.persistence import dump_store, load_store

    data = dump_store(firewall)
    if invalid == "owner":
        data["firewall_rule_groups"]["group"]["OwnerId"] = "foreign"
    elif invalid == "group":
        data["firewall_rule_group_associations"]["link"]["FirewallRuleGroupId"] = "missing"
    elif invalid == "list":
        data["firewall_domain_lists"].clear()
    elif invalid == "priority":
        data["firewall_rules"]["group"]["domains"]["Priority"] = True
    else:
        data["firewall_domains"]["domains"] = [["nested"]]
    with pytest.raises(SnapshotCorrupt):
        load_store(firewall, data)


def test_strict_backup_requires_vpc(tmp_path, firewall, state_account_id, state_region_name):
    from localstack.services.route53resolver.persistence import dump_store
    from localstack.state.backup import backup, verify
    from localstack.state.snapshot_io import JsonSnapshot

    source = tmp_path / "state"
    JsonSnapshot(source / "route53resolver" / "state.json").save(
        {state_account_id: {state_region_name: dump_store(firewall)}}
    )
    backup(source, tmp_path / "copy")
    with pytest.raises(SnapshotCorrupt, match="Missing EC2 VPC"):
        verify(tmp_path / "copy", strict=True)
