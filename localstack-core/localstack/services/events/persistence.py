"""Restore user-defined EventBridge buses and reconnect their delivery services."""

from dataclasses import asdict
from datetime import datetime
from functools import partial
from pathlib import Path

from localstack import config
from localstack.services.events.event_bus import EventBusService
from localstack.services.events.models import EventBus, EventsStore, Rule, events_stores
from localstack.services.events.provider import EventsProvider
from localstack.services.events.rule import RuleService
from localstack.services.plugins import Service
from localstack.state.persistence import RegionalSnapshot, persist_mutations, service_snapshot

MUTATIONS = {
    "CreateEventBus",
    "UpdateEventBus",
    "DeleteEventBus",
    "PutPermission",
    "RemovePermission",
    "PutRule",
    "EnableRule",
    "DisableRule",
    "DeleteRule",
    "PutTargets",
    "RemoveTargets",
    "TagResource",
    "UntagResource",
}


def dump_store(store: EventsStore) -> dict:
    buses = {}
    for name, bus in store.event_buses.items():
        record = asdict(bus)
        for field in ("creation_time", "last_modified_time"):
            record[field] = record[field].isoformat()
        record["rules"] = {
            key: value for key, value in record["rules"].items() if not value["managed_by"]
        }
        buses[name] = record
    if not buses:
        return {}
    arns = {bus.arn for bus in store.event_buses.values()}
    arns.update(
        rule.arn
        for bus in store.event_buses.values()
        for rule in bus.rules.values()
        if not rule.managed_by
    )
    return {
        "buses": buses,
        "tags": {key: store.TAGS.tags[key] for key in arns if key in store.TAGS.tags},
    }


def load_store(provider: EventsProvider, store: EventsStore, state: dict) -> None:
    store.TAGS.tags.update(state["tags"])
    for name, data in state["buses"].items():
        bus = EventBus(
            **{
                k: v
                for k, v in data.items()
                if k not in {"rules", "creation_time", "last_modified_time"}
            }
        )
        bus.creation_time = datetime.fromisoformat(data["creation_time"])
        bus.last_modified_time = datetime.fromisoformat(data["last_modified_time"])
        store.event_buses[name] = bus
        provider._event_bus_services_store[bus.arn] = EventBusService(bus)
        for key, fields in data["rules"].items():
            rule = Rule(**{k: v for k, v in fields.items() if k != "created_by"})
            bus.rules[key] = rule
            service = RuleService(rule)
            provider._rule_services_store[rule.arn] = service
            for target in rule.targets.values():
                provider.create_target_sender(
                    target, rule.arn, rule.name, rule.region, rule.account_id
                )
            if service.schedule_cron and rule.targets:
                service.create_schedule_job(
                    provider._get_scheduled_rule_job_function(rule.account_id, rule.region, rule)
                )


def enable_persistence(service: Service, provider: EventsProvider) -> None:
    state = RegionalSnapshot(
        service_snapshot(Path(config.dirs.data) / "events" / "state.json"),
        events_stores,
        dump_store,
        partial(load_store, provider),
    )
    state.load()
    table = service.skeleton.dispatch_table
    persist_mutations(table, MUTATIONS.intersection(table), state.save)
