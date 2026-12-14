"""Secrets Manager snapshots for Moto primary secrets and regional replicas."""

from pathlib import Path
from threading import Lock

from moto.core.base_backend import BackendDict
from moto.secretsmanager.models import FakeSecret, ReplicaSecret

from localstack import config
from localstack.services.plugins import Service
from localstack.state import StateVisitor
from localstack.state.persistence import JsonSnapshot, persist_mutations, service_snapshot

MUTATIONS = {
    "CancelRotateSecret",
    "CreateSecret",
    "DeleteResourcePolicy",
    "DeleteSecret",
    "PutResourcePolicy",
    "PutSecretValue",
    "RemoveRegionsFromReplication",
    "ReplicateSecretToRegions",
    "RestoreSecret",
    "StopReplicationToReplica",
    "TagResource",
    "UntagResource",
    "UpdateSecret",
    "UpdateSecretVersionStage",
}

SECRET_FIELDS = (
    "arn",
    "description",
    "tags",
    "kms_key_id",
    "default_version_id",
    "policy",
    "created_date",
    "last_changed_date",
    "last_accessed_date",
    "deleted_date",
    "rotation_requested",
    "rotation_enabled",
    "rotation_lambda_arn",
    "auto_rotate_after_days",
    "last_rotation_date",
    "next_rotation_date",
)


def _encode_binary(fields: dict) -> dict:
    # Moto receives base64 text on creation and base64 bytes on provider updates.
    if isinstance(value := fields.get("secret_binary"), bytes):
        return {**fields, "secret_binary": {"bytes": value.decode("ascii")}}
    return fields


def _decode_binary(fields: dict) -> dict:
    if isinstance(value := fields.get("secret_binary"), dict):
        return {**fields, "secret_binary": value["bytes"].encode("ascii")}
    return fields


def serialize_secret(secret: FakeSecret) -> dict:
    return {
        "fields": {key: getattr(secret, key) for key in SECRET_FIELDS},
        "versions": {key: _encode_binary(version) for key, version in secret.versions.items()},
        "replicas": [
            {"region": replica.region, "config": replica.config, "active": replica.has_replica}
            for replica in secret.replicas
        ],
    }


def restore_secret(account: str, region: str, name: str, record: dict) -> FakeSecret:
    secret = FakeSecret(account, region, name, secret_version={}, version_id="")
    fields = record["fields"]
    for key in SECRET_FIELDS:
        setattr(secret, key, fields[key])
    secret.versions = {key: _decode_binary(version) for key, version in record["versions"].items()}
    # The versions map is authoritative. Moto's initial value can be stale after rotation.
    current = secret.versions.get(secret.default_version_id, {})
    secret.secret_string = current.get("secret_string")
    secret.secret_binary = current.get("secret_binary")
    secret.version_stages = current.get("version_stages")
    for data in record["replicas"]:
        settings = data["config"]
        replica = ReplicaSecret(
            secret, data["region"], settings["Status"], settings["StatusMessage"]
        )
        replica.has_replica = data["active"]
        replica.config = settings
        secret.replicas.append(replica)
    return secret


class SecretsPersistence(StateVisitor):
    def __init__(self, snapshot: JsonSnapshot):
        self.snapshot = snapshot
        self.lock = Lock()

    def visit(self, state_container: BackendDict) -> None:
        self.backends = state_container
        state = self.snapshot.load()
        if state is None:
            return
        for account, regions in state.items():
            for region, records in regions.items():
                backend = self.backends[account][region]
                for name, record in records.items():
                    secret = restore_secret(account, region, name, record)
                    backend.secrets[name] = secret
                    for replica in secret.replicas:
                        if replica.has_replica:
                            self.backends[account][replica.region].secrets[replica.arn] = replica

    def save(self) -> None:
        with self.lock:
            state = {}
            for account, regions in list(self.backends.items()):
                for region, backend in list(regions.items()):
                    records = {
                        secret.name: serialize_secret(secret)
                        for secret in list(backend.secrets.values())
                        if isinstance(secret, FakeSecret)
                    }
                    if records:
                        state.setdefault(account, {})[region] = records
            self.snapshot.save(state)


def enable_persistence(service: Service) -> None:
    snapshot = service_snapshot(Path(config.dirs.data) / "secretsmanager" / "secrets.json")
    visitor = SecretsPersistence(snapshot)
    service.accept_state_visitor(visitor)
    table = service.skeleton.dispatch_table
    persist_mutations(table, MUTATIONS, visitor.save)

    # Lambda rotation can call PutSecretValue and UpdateSecretVersionStage on another
    # request thread. Never hold the mutation lock while waiting for the function.
    rotate = table["RotateSecret"]

    def rotate_and_save(context, request):
        result = rotate(context, request)
        visitor.save()
        return result

    table["RotateSecret"] = rotate_and_save
