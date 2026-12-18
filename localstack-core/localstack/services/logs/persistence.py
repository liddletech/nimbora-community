"""Persist log streams without sending restored events to subscribers."""

from pathlib import Path

from moto.logs.models import LogEvent, LogsBackend, logs_backends

from localstack import config
from localstack.services.logs.models import logs_stores
from localstack.services.plugins import Service
from localstack.state.persistence import persist_mutations, service_snapshot

MUTATIONS = {
    "CreateLogGroup",
    "DeleteLogGroup",
    "CreateLogStream",
    "DeleteLogStream",
    "PutLogEvents",
    "PutRetentionPolicy",
    "DeleteRetentionPolicy",
    "TagLogGroup",
    "UntagLogGroup",
    "TagResource",
    "UntagResource",
    "AssociateKmsKey",
    "DisassociateKmsKey",
}


def dump_groups(backend: LogsBackend, tags: dict) -> dict:
    groups = {}
    for name, group in list(backend.groups.items()):
        groups[name] = {
            "created": group.creation_time,
            "retention": group.retention_in_days,
            "kms": group.kms_key_id,
            "tags": tags.get(group.arn, {}),
            "streams": {
                key: {
                    "created": stream.creation_time,
                    "ingested": stream.last_ingestion_time,
                    "bytes": stream.stored_bytes,
                    "token": stream.upload_sequence_token,
                    "events": [event.to_filter_dict() for event in stream.events],
                }
                for key, stream in list(group.streams.items())
            },
        }
    return groups


def load_groups(backend: LogsBackend, tags: dict, groups: dict) -> None:
    for name, data in groups.items():
        group = backend.create_log_group(
            name, data["tags"], RetentionInDays=data["retention"], kmsKeyId=data["kms"]
        )
        tags[group.arn] = data["tags"]
        group.creation_time = data["created"]
        for key, record in data["streams"].items():
            group.create_log_stream(key)
            stream = group.streams[key]
            stream.creation_time = record["created"]
            stream.last_ingestion_time = record["ingested"]
            stream.stored_bytes = record["bytes"]
            stream.upload_sequence_token = record["token"]
            for item in record["events"]:
                event = LogEvent(item["ingestionTime"], item)
                event.event_id = int(item["eventId"])
                LogEvent._event_id = max(LogEvent._event_id, event.event_id + 1)
                stream.events.append(event)


def enable_persistence(service: Service) -> None:
    snapshot = service_snapshot(Path(config.dirs.data) / "logs" / "state.json")
    for account, regions in (snapshot.load() or {}).items():
        for region, groups in regions.items():
            load_groups(logs_backends[account][region], logs_stores[account][region].TAGS, groups)

    def save() -> None:
        state = {}
        for account, regions in list(logs_backends.items()):
            for region, backend in list(regions.items()):
                if backend.groups:
                    state.setdefault(account, {})[region] = dump_groups(
                        backend, logs_stores[account][region].TAGS
                    )
        snapshot.save(state)

    persist_mutations(service.skeleton.dispatch_table, MUTATIONS, save)
