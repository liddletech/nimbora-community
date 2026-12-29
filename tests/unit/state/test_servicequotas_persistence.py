import pytest

from localstack.aws.api import CommonServiceException
from localstack.state.snapshot_io import SnapshotCorrupt


@pytest.fixture
def quotas(state_account_id, state_region_name):
    from localstack.services.servicequotas.provider import QuotaService

    return QuotaService(), state_account_id, state_region_name


def test_override_and_reset(quotas):
    service, account, region = quotas
    args = (account, region, "vpc", "L-F678F1CE")
    baseline = service.quota(*args, default=True)
    service.set_override(*args, 12)
    assert service.quota(*args)["Value"] == 12
    assert service.quota(*args, default=True) == baseline
    service.clear_override(*args)
    assert service.quota(*args)["Value"] == baseline["Value"]


@pytest.mark.parametrize("value", [True, None, "5", float("inf"), float("nan"), -1])
def test_invalid_override(quotas, value):
    service, account, region = quotas
    with pytest.raises(CommonServiceException):
        service.set_override(account, region, "vpc", "L-F678F1CE", value)


@pytest.mark.parametrize(
    "broken",
    [
        {"vpc": {"invalid": 5}},
        {"vpc": {"L-F678F1CE": False}},
        {"invalid": {}},
        {"vpc": {"L-3248932A": 12}},
    ],
)
def test_invalid_snapshot(broken):
    from localstack.services.servicequotas.persistence import validate_store

    with pytest.raises(SnapshotCorrupt):
        validate_store(broken)


def test_quota_encrypted_backup(quotas, tmp_path, monkeypatch):
    import os

    from localstack import config
    from localstack.services.servicequotas.persistence import enable_persistence
    from localstack.services.servicequotas.provider import QuotaService
    from localstack.state.backup import backup, restore
    from localstack.state.snapshot_io import JsonSnapshot

    service, account, region = quotas
    key = tmp_path / "key"
    key.write_bytes(os.urandom(32))
    monkeypatch.setenv("PERSISTENCE_KEY_FILE", str(key))
    monkeypatch.setattr(config, "SNAPSHOT_SAVE_STRATEGY", "ON_REQUEST")
    monkeypatch.setattr(config.dirs, "data", str(tmp_path / "source"))
    enable_persistence(service)
    args = (account, region, "lambda", "L-B99A9384")
    service.set_override(*args, 42)
    snapshot = JsonSnapshot(tmp_path / "source/service-quotas/state.json")
    for path in (snapshot.path, snapshot.mirror):
        assert b"L-B99A9384" not in path.read_bytes()
    assert snapshot.load() == {account: {region: {"lambda": {"L-B99A9384": 42}}}}
    backup(tmp_path / "source", tmp_path / "copy", strict=True)
    restore(tmp_path / "copy", tmp_path / "restored", strict=True)
    monkeypatch.setattr(config.dirs, "data", str(tmp_path / "restored"))
    restored = QuotaService()
    enable_persistence(restored)
    assert restored.quota(*args)["Value"] == 42
    restored.clear_override(*args)
    reset = QuotaService()
    enable_persistence(reset)
    assert reset.quota(*args)["Value"] == 1000


@pytest.mark.parametrize(
    "request_args,expected",
    [
        ({"ServiceCode": "unknown"}, "NoSuchResourceException"),
        ({"ServiceCode": "vpc", "QuotaCode": "missing"}, "NoSuchResourceException"),
        ({"ServiceCode": "vpc", "NextToken": "malformed"}, "InvalidPaginationTokenException"),
        ({"ServiceCode": "vpc", "MaxResults": 101}, "IllegalArgumentException"),
    ],
)
def test_quota_errors(quotas, request_args, expected):
    from types import SimpleNamespace

    service, account, region = quotas
    context = SimpleNamespace(
        account_id=account, region=region, operation=SimpleNamespace(name="ListServiceQuotas")
    )
    with pytest.raises(CommonServiceException) as error:
        service.dispatch(context, request_args)
    assert error.value.code == expected
