"""Persist KMS state only inside authenticated, encrypted snapshots."""

import logging
from base64 import b64decode, b64encode
from datetime import datetime
from pathlib import Path
from uuid import UUID

from localstack import config
from localstack.services.kms.models import (
    RESERVED_ALIASES,
    KmsAlias,
    KmsCryptoKey,
    KmsGrant,
    KmsKey,
    KmsStore,
    kms_stores,
)
from localstack.services.plugins import Service
from localstack.state.persistence import RegionalSnapshot, persist_requests, service_snapshot
from localstack.state.snapshot_io import SnapshotCorrupt
from localstack.utils.aws.arns import kms_key_arn

LOG = logging.getLogger(__name__)

MUTATIONS = {
    "CreateKey",
    "DisableKey",
    "EnableKey",
    "ScheduleKeyDeletion",
    "CancelKeyDeletion",
    "UpdateKeyDescription",
    "ReplicateKey",
    "PutKeyPolicy",
    "CreateGrant",
    "RetireGrant",
    "RevokeGrant",
    "CreateAlias",
    "UpdateAlias",
    "DeleteAlias",
    "EnableKeyRotation",
    "DisableKeyRotation",
    "RotateKeyOnDemand",
    "TagResource",
    "UntagResource",
    "ImportKeyMaterial",
    "DeleteImportedKeyMaterial",
}
MATERIAL = ("key_material", "pending_key_material", "private_key", "public_key")


def _metadata(fields: dict) -> dict:
    return {k: v.isoformat() if isinstance(v, datetime) else v for k, v in fields.items()}


def _restore_metadata(fields: dict) -> dict:
    restored = fields.copy()
    for field in ("CreationDate", "DeletionDate", "LastUpdateDate", "ValidTo"):
        if isinstance(restored.get(field), str):
            restored[field] = datetime.fromisoformat(restored[field])
    return restored


def _encode(value: bytes | None) -> str | None:
    return b64encode(value).decode("ascii") if value is not None else None


def _decode(value: str | None) -> bytes | None:
    return b64decode(value, validate=True) if value is not None else None


def dump_key(key: KmsKey) -> dict:
    return {
        "metadata": _metadata(key.metadata),
        "policy": key.policy,
        "internal_id": str(key._internal_key_id),
        "rotation": key.is_key_rotation_enabled,
        "period": key.rotation_period_in_days,
        "next": key.next_rotation_date.isoformat() if key.next_rotation_date else None,
        "previous": [_encode(value) for value in key.previous_keys],
        "material": {field: _encode(getattr(key.crypto_key, field)) for field in MATERIAL},
    }


def load_key(record: dict) -> KmsKey:
    # Both constructors generate new material. Restore only the explicit snapshot fields.
    key = KmsKey.__new__(KmsKey)
    key.metadata = _restore_metadata(record["metadata"])
    key.policy = record["policy"]
    key._internal_key_id = UUID(record["internal_id"])
    key.is_key_rotation_enabled = record["rotation"]
    key.rotation_period_in_days = record["period"]
    key.next_rotation_date = datetime.fromisoformat(record["next"]) if record["next"] else None
    key.previous_keys = [_decode(value) for value in record["previous"]]
    key.crypto_key = KmsCryptoKey.__new__(KmsCryptoKey)
    key.crypto_key.key_spec = key.metadata["KeySpec"]
    for field in MATERIAL:
        setattr(key.crypto_key, field, _decode(record["material"][field]))
    return key


def dump_store(store: KmsStore) -> dict:
    if not (store.keys or store.grants or store.aliases):
        return {}
    return {
        "keys": {uid: dump_key(key) for uid, key in store.keys.items()},
        "aliases": {name: _metadata(alias.metadata) for name, alias in store.aliases.items()},
        "grants": {
            uid: {"metadata": _metadata(grant.metadata), "token": grant.token}
            for uid, grant in store.grants.items()
        },
        "tags": {
            key.metadata["Arn"]: store.tags.get_tags(key.metadata["Arn"])
            for key in store.keys.values()
        },
    }


def validate_store(data: dict, account: str, region: str) -> None:
    for uid, record in data["keys"].items():
        meta = record["metadata"]
        if meta["KeyId"] != uid or meta["Arn"] != kms_key_arn(uid, account, region):
            raise SnapshotCorrupt("KMS key identity mismatch")
        if meta["KeyState"] != "PendingImport" and not record["material"]["key_material"]:
            raise SnapshotCorrupt("Missing KMS key material")
    for name, alias in data["aliases"].items():
        if alias["AliasName"] != name or alias["TargetKeyId"].split("/")[-1] not in data["keys"]:
            raise SnapshotCorrupt("Invalid KMS alias target")


def load_store(store: KmsStore, data: dict) -> None:
    validate_store(data, store._account_id, store._region_name)
    store.keys.update({uid: load_key(record) for uid, record in data["keys"].items()})
    for name, fields in data["aliases"].items():
        alias = KmsAlias.__new__(KmsAlias)
        alias.metadata = _restore_metadata(fields)
        store.aliases[name] = alias
    for uid, record in data["grants"].items():
        grant = KmsGrant.__new__(KmsGrant)
        grant.metadata = _restore_metadata(record["metadata"])
        grant.token = record["token"]
        store.grants[uid] = grant
        store.grant_tokens[grant.token] = uid
    for arn, tags in data["tags"].items():
        store.tags.update_tags(arn, tags)


def enable_persistence(service: Service) -> None:
    snapshot = service_snapshot(Path(config.dirs.data) / "kms" / "state.json")
    state = RegionalSnapshot(snapshot, kms_stores, dump_store, load_store)
    state.load()
    if not snapshot.encrypted:
        LOG.warning("KMS keys are memory-only without PERSISTENCE_KEY_FILE")
        return

    def checkpoint(context, request):
        # Resolving a reserved alias can create its key during an otherwise read-only operation.
        if context.operation.name in MUTATIONS or any(
            isinstance(value, str) and value.split(":")[-1] in RESERVED_ALIASES
            for field, value in request.items()
            if field.endswith("KeyId")
        ):
            state.save()

    table = service.skeleton.dispatch_table
    persist_requests(table, set(table), checkpoint)
