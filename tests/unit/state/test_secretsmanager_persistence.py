import json

import pytest
from moto.secretsmanager.models import FakeSecret

from localstack.services.secretsmanager.persistence import restore_secret, serialize_secret
from localstack.utils.strings import long_uid


@pytest.fixture
def secret(state_account_id, state_region_name):
    version_id = long_uid()
    version = {
        "version_id": version_id,
        "version_stages": ["AWSCURRENT"],
        "secret_binary": b"AP8=",
        "createdate": 123,
    }
    secret = FakeSecret(
        state_account_id, state_region_name, "example", version, version_id, secret_binary="AP8="
    )
    secret.last_accessed_date = 456
    return secret


def test_secret_snapshot_preserves_binary_and_rotation(secret):
    secret.rotation_enabled = True
    secret.rotation_requested = True
    secret.auto_rotate_after_days = 14
    secret.last_rotation_date = 123
    secret.next_rotation_date = 123 + 14 * 86400
    secret.secret_string = "discarded-initial-value"

    data = json.dumps(serialize_secret(secret))
    assert "discarded-initial-value" not in data
    restored = restore_secret(secret.account_id, secret.region, secret.name, json.loads(data))
    assert restored.arn == secret.arn
    assert restored.default_version_id == secret.default_version_id
    assert restored.versions == secret.versions
    assert restored.secret_binary == b"AP8="
    assert restored.last_accessed_date == secret.last_accessed_date
    assert restored.to_dict() == secret.to_dict()


def test_secret_snapshot_without_versions(secret):
    secret.versions.clear()
    secret.default_version_id = None
    restored = restore_secret(
        secret.account_id, secret.region, secret.name, serialize_secret(secret)
    )
    assert restored.default_version_id is None
    assert not restored.versions
    assert restored.secret_binary is None
