import json
import os
from base64 import b64encode

import pytest
from cryptography.exceptions import InvalidTag

from localstack.services.kms.models import (
    KmsAlias,
    KmsGrant,
    KmsKey,
    KmsStore,
    deserialize_ciphertext_blob,
)
from localstack.services.stores import AccountRegionBundle
from localstack.state.backup import backup, verify
from localstack.state.snapshot_io import JsonSnapshot, SnapshotCorrupt


@pytest.fixture
def kms_snapshot(tmp_path, monkeypatch):
    key = tmp_path / "key"
    key.write_bytes(os.urandom(32))
    monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(key))
    return JsonSnapshot(tmp_path / "state/kms/state.json")


@pytest.fixture
def store(state_account_id, state_region_name):
    store = AccountRegionBundle("kms", KmsStore)[state_account_id][state_region_name]
    key = KmsKey({}, state_account_id, state_region_name)
    key_id = key.metadata["KeyId"]
    store.keys[key_id] = key
    store.tags.update_tags(key.metadata["Arn"], {"env": "test"})
    store.aliases["alias/test"] = KmsAlias(
        {"AliasName": "alias/test", "TargetKeyId": key_id}, state_account_id, state_region_name
    )
    grant = KmsGrant({"KeyId": key_id}, state_account_id, state_region_name)
    store.grants[grant.metadata["GrantId"]] = grant
    return store


def test_encrypted_rotation_recovery(kms_snapshot, store, state_account_id, state_region_name):
    from localstack.services.kms.persistence import dump_store, load_store

    key = next(iter(store.keys.values()))
    before = key.encrypt(b"before")
    key.rotate_key_on_demand()
    after = key.encrypt(b"after")
    key.is_key_rotation_enabled = True
    key.rotation_period_in_days = 123
    key._update_key_rotation_date()
    kms_snapshot.save({state_account_id: {state_region_name: dump_store(store)}})
    for path in (kms_snapshot.path, kms_snapshot.mirror):
        raw = path.read_bytes()
        assert "encrypted" in json.loads(raw)
        assert b"alias/test" not in raw
        assert b64encode(key.crypto_key.key_material) not in raw
        assert b64encode(key.previous_keys[0]) not in raw
    kms_snapshot.path.write_bytes(b"{")
    restored = AccountRegionBundle("kms", KmsStore)[state_account_id][state_region_name]
    load_store(restored, kms_snapshot.load()[state_account_id][state_region_name])
    item = restored.keys[key.metadata["KeyId"]]
    assert item.metadata == key.metadata
    assert item.policy == key.policy
    assert item.next_rotation_date == key.next_rotation_date
    assert item.rotation_period_in_days == 123 and item.is_key_rotation_enabled
    assert item.decrypt(deserialize_ciphertext_blob(before)) == b"before"
    assert item.decrypt(deserialize_ciphertext_blob(after)) == b"after"
    assert restored.tags.get_tags(key.metadata["Arn"]) == {"env": "test"}
    assert restored.aliases["alias/test"].metadata == store.aliases["alias/test"].metadata
    grant = next(iter(store.grants.values()))
    assert restored.grant_tokens[grant.token] == grant.metadata["GrantId"]


@pytest.mark.parametrize("spec", ["RSA_2048", "ECC_NIST_P256", "HMAC_256"])
def test_key_material_roundtrip(spec, state_account_id, state_region_name):
    from localstack.services.kms.persistence import dump_key, load_key

    key = KmsKey(
        {
            "KeySpec": spec,
            "KeyUsage": "GENERATE_VERIFY_MAC" if spec.startswith("HMAC") else "SIGN_VERIFY",
        },
        state_account_id,
        state_region_name,
    )
    key.schedule_key_deletion(7)
    restored = load_key(json.loads(json.dumps(dump_key(key))))
    assert restored.metadata == key.metadata
    assert vars(restored.crypto_key) == vars(key.crypto_key)
    assert restored._internal_key_id == key._internal_key_id


def test_missing_or_wrong_key_preserves_both_copies(kms_snapshot, tmp_path, monkeypatch):
    kms_snapshot.save({})
    content = kms_snapshot.path.read_bytes()
    monkeypatch.delenv("PERSISTENCE_KEY_FILE")
    with pytest.raises(ValueError):
        JsonSnapshot(kms_snapshot.path).load()
    wrong = tmp_path / "wrong"
    wrong.write_bytes(os.urandom(32))
    monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(wrong))
    with pytest.raises(InvalidTag):
        JsonSnapshot(kms_snapshot.path).load()
    assert kms_snapshot.path.read_bytes() == kms_snapshot.mirror.read_bytes() == content


def test_no_plaintext_kms_snapshot(tmp_path, monkeypatch):
    monkeypatch.delenv("PERSISTENCE_KEY_FILE", raising=False)
    kms_snapshot = JsonSnapshot(tmp_path / "state/kms/state.json")
    with pytest.raises(ValueError):
        kms_snapshot.save({})
    assert not kms_snapshot.path.exists()
    kms_snapshot.path.parent.mkdir(parents=True, exist_ok=True)
    for path in (kms_snapshot.path, kms_snapshot.mirror):
        path.write_text('{"version":1,"state":{}}')
    with pytest.raises(SnapshotCorrupt):
        kms_snapshot.load()


def test_strict_rejects_orphan_alias(
    kms_snapshot, store, state_account_id, state_region_name, tmp_path
):
    from localstack.services.kms.persistence import dump_store

    state = dump_store(store)
    state["keys"].clear()
    kms_snapshot.save({state_account_id: {state_region_name: state}})
    backup(tmp_path / "state", tmp_path / "copy")
    with pytest.raises(SnapshotCorrupt):
        verify(tmp_path / "copy", strict=True)


@pytest.mark.parametrize("encrypted", [False, True])
def test_provider_manual_checkpoint(kms_snapshot, store, monkeypatch, encrypted):
    from types import SimpleNamespace

    from localstack.services.kms import persistence
    from localstack.state.persistence import DeferredSnapshot

    if not encrypted:
        monkeypatch.delenv("PERSISTENCE_KEY_FILE")
    snapshot = DeferredSnapshot(kms_snapshot.path, "MANUAL", 0)
    monkeypatch.setattr(persistence, "service_snapshot", lambda path: snapshot)
    stores = AccountRegionBundle("kms", KmsStore)
    stores[store._account_id][store._region_name].keys.update(store.keys)
    monkeypatch.setattr(persistence, "kms_stores", stores)
    table = dict.fromkeys(["DescribeKey", "DisableKey"], lambda context, request: {})
    service = SimpleNamespace(skeleton=SimpleNamespace(dispatch_table=table))
    persistence.enable_persistence(service)
    for operation in table:
        context = SimpleNamespace(operation=SimpleNamespace(name=operation))
        table[operation](context, {})
        assert snapshot.pending == (encrypted and operation == "DisableKey")
    assert not snapshot.path.exists()
    snapshot.flush()
    if encrypted:
        assert "encrypted" in json.loads(snapshot.path.read_bytes())
        assert snapshot.load()[store._account_id][store._region_name]["keys"]
    else:
        assert not snapshot.path.exists()
        assert not snapshot.mirror.exists()
