import os
from base64 import b64encode

import pytest
from cryptography.exceptions import InvalidTag
from moto.acm.models import AWSCertificateManagerBackend, CertBundle

from localstack.state.backup import backup, restore, verify
from localstack.state.snapshot_io import JsonSnapshot, SnapshotCorrupt


@pytest.fixture
def backend(state_account_id, state_region_name):
    backend = AWSCertificateManagerBackend(state_region_name, state_account_id)
    cert = CertBundle.generate_cert("example.test", state_account_id, state_region_name)
    cert.tags["stage"] = "private-test-tag"
    backend._certificates[cert.arn] = cert
    backend._set_idempotency_token_arn("request", cert.arn)
    return backend


@pytest.fixture
def acm_snapshot(tmp_path, monkeypatch):
    key = tmp_path / "key"
    key.write_bytes(os.urandom(32))
    monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(key))
    return JsonSnapshot(tmp_path / "state/acm/state.json")


def save_backend(acm_snapshot, backend):
    from localstack.services.acm.persistence import dump_backend

    acm_snapshot.save({backend.account_id: {backend.region_name: dump_backend(backend)}})


def test_encrypted_backup(acm_snapshot, backend, tmp_path):
    from localstack.services.acm.persistence import load_backend

    save_backend(acm_snapshot, backend)
    (cert,) = backend._certificates.values()
    backup(tmp_path / "state", tmp_path / "copy", strict=True)
    for path in (tmp_path / "copy").rglob("*"):
        if path.is_file():
            content = path.read_bytes()
            for secret in (
                cert.key,
                b64encode(cert.key),
                b"PRIVATE KEY",
                b"private-test-tag",
                cert.arn.encode(),
            ):
                assert secret not in content
    restore(tmp_path / "copy", tmp_path / "restored", strict=True)
    state = JsonSnapshot(tmp_path / "restored/acm/state.json").load()
    recovered = AWSCertificateManagerBackend(backend.region_name, backend.account_id)
    load_backend(recovered, state[backend.account_id][backend.region_name])
    restored = recovered.get_certificate(cert.arn)
    assert restored.key == cert.key
    assert restored.cert == cert.cert
    assert restored.chain == cert.chain
    assert restored.created_at == cert.created_at
    assert restored.tags == cert.tags
    assert recovered._get_arn_from_idempotency_token("request") == cert.arn


def test_no_plaintext(tmp_path, monkeypatch):
    monkeypatch.delenv("PERSISTENCE_KEY_FILE", raising=False)
    acm_snapshot = JsonSnapshot(tmp_path / "state/acm/state.json")
    with pytest.raises(ValueError):
        acm_snapshot.save({})
    assert not acm_snapshot.path.exists()
    acm_snapshot.path.parent.mkdir(parents=True, exist_ok=True)
    for path in (acm_snapshot.path, acm_snapshot.mirror):
        path.write_text('{"version":1,"state":{}}')
    with pytest.raises(SnapshotCorrupt):
        acm_snapshot.load()


def test_wrong_or_missing_key(acm_snapshot, backend, monkeypatch, tmp_path):
    save_backend(acm_snapshot, backend)
    content = acm_snapshot.path.read_bytes()
    monkeypatch.delenv("PERSISTENCE_KEY_FILE")
    with pytest.raises(ValueError):
        JsonSnapshot(acm_snapshot.path).load()
    wrong = tmp_path / "wrong"
    wrong.write_bytes(os.urandom(32))
    monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(wrong))
    with pytest.raises(InvalidTag):
        JsonSnapshot(acm_snapshot.path).load()
    assert acm_snapshot.path.read_bytes() == acm_snapshot.mirror.read_bytes() == content


@pytest.mark.parametrize("field", ["key", "cert", "chain"])
def test_strict_rejects_invalid_material(acm_snapshot, backend, tmp_path, field):
    from localstack.services.acm.persistence import dump_backend

    data = dump_backend(backend)
    (cert,) = data["certificates"].values()
    cert[field] = "broken"
    acm_snapshot.save({backend.account_id: {backend.region_name: data}})
    backup(tmp_path / "state", tmp_path / "copy")
    with pytest.raises(SnapshotCorrupt):
        verify(tmp_path / "copy", strict=True)


def test_foreign_certificate_rejected(backend):
    from localstack.services.acm.persistence import dump_backend, load_backend

    data = dump_backend(backend)
    arn, record = data["certificates"].popitem()
    data["certificates"][arn.replace(backend.region_name, "foreign")] = record
    data["tokens"].clear()
    with pytest.raises(SnapshotCorrupt):
        load_backend(backend, data)


def test_deleted_certificate_drops_request_token(backend):
    from localstack.services.acm.persistence import dump_backend

    (arn,) = backend._certificates
    backend.delete_certificate(arn)
    assert not dump_backend(backend)
