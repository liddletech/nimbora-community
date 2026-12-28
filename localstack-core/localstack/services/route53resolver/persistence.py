"""Persist DNS Firewall configuration independently of Resolver endpoints and query logs."""

from pathlib import Path

from moto.route53resolver.models import route53resolver_backends

from localstack import config
from localstack.services.plugins import Service
from localstack.services.route53resolver.models import Route53ResolverStore, route53resolver_stores
from localstack.state.persistence import RegionalSnapshot, persist_mutations, service_snapshot
from localstack.state.snapshot_io import SnapshotCorrupt
from localstack.utils.aws import arns

MUTATIONS = {
    "CreateFirewallDomainList",
    "UpdateFirewallDomains",
    "DeleteFirewallDomainList",
    "CreateFirewallRuleGroup",
    "DeleteFirewallRuleGroup",
    "CreateFirewallRule",
    "UpdateFirewallRule",
    "DeleteFirewallRule",
    "AssociateFirewallRuleGroup",
    "UpdateFirewallRuleGroupAssociation",
    "DisassociateFirewallRuleGroup",
    "TagResource",
    "UntagResource",
}
RESOURCES = {
    "firewall_domain_lists": arns.route53_resolver_firewall_domain_list_arn,
    "firewall_rule_groups": arns.route53_resolver_firewall_rule_group_arn,
    "firewall_rule_group_associations": arns.route53_resolver_firewall_rule_group_associations_arn,
}
FIELDS = (*RESOURCES, "firewall_domains", "firewall_rules")


def dump_store(store: Route53ResolverStore) -> dict:
    data = {field: getattr(store, field) for field in FIELDS}
    if not any(data.values()):
        return {}
    tagger = route53resolver_backends[store._account_id][store._region_name].tagger
    data["tags"] = {
        item["Arn"]: tagger.tags[item["Arn"]].copy()
        for field in RESOURCES
        for item in data[field].values()
        if item["Arn"] in tagger.tags
    }
    return data


def validate_store(data: dict, account: str, region: str) -> None:
    try:
        if set(data) != {*FIELDS, "tags"} or not all(isinstance(v, dict) for v in data.values()):
            raise ValueError
        resources = set()
        for field, make_arn in RESOURCES.items():
            for key, item in data[field].items():
                if not key or item["Id"] != key or item["Arn"] != make_arn(key, account, region):
                    raise ValueError
                resources.add(item["Arn"])
        for arn, tags in data["tags"].items():
            if arn not in resources or not all(
                isinstance(v, str) or v is None for v in tags.values()
            ):
                raise ValueError
        lists = data["firewall_domain_lists"]
        domains = data["firewall_domains"]
        groups = data["firewall_rule_groups"]
        rules = data["firewall_rules"]
        if domains.keys() - lists.keys() or rules.keys() != groups.keys():
            raise ValueError
        for key, item in lists.items():
            values = domains.get(key, [])
            if (
                item["ManagedOwnerName"] != account
                or not isinstance(values, list)
                or item["DomainCount"] != len(values)
                or not all(isinstance(v, str) and v for v in values)
            ):
                raise ValueError
        for key, group in groups.items():
            if group["OwnerId"] != account or group["RuleCount"] != len(rules[key]):
                raise ValueError
            for list_id, rule in rules[key].items():
                if (
                    list_id not in lists
                    or rule["FirewallDomainListId"] != list_id
                    or rule["FirewallRuleGroupId"] != key
                    or rule["Action"] not in ("ALLOW", "BLOCK", "ALERT")
                    or type(rule["Priority"]) is not int
                    or rule["Priority"] < 1
                ):
                    raise ValueError
        links = set()
        for link in data["firewall_rule_group_associations"].values():
            pair = (link["FirewallRuleGroupId"], link["VpcId"])
            if (
                pair in links
                or pair[0] not in groups
                or not pair[1].startswith("vpc-")
                or type(link["Priority"]) is not int
                or not 100 <= link["Priority"] < 9900
            ):
                raise ValueError
            links.add(pair)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise SnapshotCorrupt("Invalid Route 53 Resolver DNS Firewall configuration") from exc


def load_store(store: Route53ResolverStore, data: dict) -> None:
    account, region = store._account_id, store._region_name
    validate_store(data, account, region)
    for field in FIELDS:
        getattr(store, field).update(data[field])
    route53resolver_backends[account][region].tagger.tags.update(data["tags"])


def enable_persistence(service: Service) -> None:
    state = RegionalSnapshot(
        service_snapshot(Path(config.dirs.data) / "route53resolver" / "state.json"),
        route53resolver_stores,
        dump_store,
        load_store,
    )
    state.load()
    persist_mutations(service.skeleton.dispatch_table, MUTATIONS, state.save)
