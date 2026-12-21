"""Hosted zones and record sets for the partition-scoped Route 53 backend."""

from moto.route53.models import DelegationSet, FakeZone, Route53Backend, route53_backends

from localstack import config
from localstack.constants import DEFAULT_AWS_ACCOUNT_ID
from localstack.dns.models import RecordType, TargetRecord
from localstack.services.plugins import Service
from localstack.state.persistence import persist_moto_backends

MUTATIONS = {
    "CreateHostedZone",
    "DeleteHostedZone",
    "UpdateHostedZoneComment",
    "AssociateVPCWithHostedZone",
    "DisassociateVPCFromHostedZone",
    "ChangeResourceRecordSets",
    "ChangeTagsForResource",
    "CreateReusableDelegationSet",
    "DeleteReusableDelegationSet",
}
RECORD_FIELDS = {
    "Name": "name",
    "Type": "type_",
    "TTL": "ttl",
    "ResourceRecords": "records",
    "SetIdentifier": "set_identifier",
    "Weight": "weight",
    "Region": "region",
    "HealthCheckId": "health_check",
    "HostedZoneName": "hosted_zone_name",
    "HostedZoneId": "hosted_zone_id",
    "AliasTarget": "alias_target",
    "Failover": "failover",
    "GeoLocation": "geo_location",
    "MultiValueAnswer": "multi_value",
}


def _delegation(data: dict) -> DelegationSet:
    delegation = DelegationSet(data["caller_reference"], data["name_servers"], data["id"])
    delegation.id = data["id"]
    delegation.location = data["location"]
    return delegation


def dump_backend(backend: Route53Backend) -> dict:
    delegations = {k: vars(v) for k, v in backend.delegation_sets.items() if v.id}
    if not (backend.zones or delegations):
        return {}
    zones = {}
    for uid, zone in backend.zones.items():
        zones[uid] = {
            "name": zone.name,
            "private_zone": zone.private_zone,
            "caller_reference": zone.caller_reference,
            "comment": getattr(zone, "comment", None),
            "vpcs": zone.vpcs,
            "delegation": vars(zone.delegation_set),
            "tags": backend.resource_tags.get(uid, {}),
            "records": [
                {key: getattr(record, attr) for key, attr in RECORD_FIELDS.items()}
                for record in zone.rrsets
            ],
            # Moto validates subsequent DELETE requests against this journal.
            "changes": zone.rr_changes,
        }
    return {"zones": zones, "delegations": delegations}


def load_backend(backend: Route53Backend, data: dict) -> None:
    for uid, fields in data["delegations"].items():
        backend.delegation_sets[uid] = _delegation(fields)
    for uid, fields in data["zones"].items():
        zone = FakeZone(
            fields["name"],
            uid,
            fields["private_zone"],
            fields["caller_reference"],
            fields["comment"],
            _delegation(fields["delegation"]),
        )
        zone.vpcs = fields["vpcs"]
        zone.rr_changes.extend(fields["changes"])
        for record in fields["records"]:
            zone.add_rrset(record)
        backend.zones[uid] = zone
        backend.resource_tags[uid].update(fields["tags"])


def dns_records(backend: Route53Backend) -> set[tuple[str, TargetRecord]]:
    records = set()
    for zone in backend.zones.values():
        if zone.private_zone:
            continue
        for rr in zone.rrsets:
            if rr.type_ not in ("A", "AAAA", "CNAME") or rr.set_identifier or rr.alias_target:
                continue
            for value in rr.records:
                record = TargetRecord(
                    target=value,
                    record_type=RecordType[rr.type_],
                    record_id=f"route53:{zone.id}:{value}",
                )
                records.add((rr.name, record))
    return records


def enable_persistence(service: Service) -> None:
    published = set()

    def refresh() -> None:
        from localstack.dns.server import get_dns_server

        server = get_dns_server()
        if not server:
            return
        current = dns_records(route53_backends[DEFAULT_AWS_ACCOUNT_ID]["aws"])
        for name, record in published - current:
            server.delete_host(name, record)
        for name, record in current - published:
            server.add_host(name, record)
        published.clear()
        published.update(current)

    persist_moto_backends(
        service.skeleton.dispatch_table,
        MUTATIONS,
        "route53",
        route53_backends,
        dump_backend,
        load_backend,
        refresh if config.is_env_true("ROUTE53_LOCAL_DNS") else None,
    )
