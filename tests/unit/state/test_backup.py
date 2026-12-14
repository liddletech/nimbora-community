import pytest

from localstack.state.backup import backup, restore, verify


@pytest.fixture
def state(tmp_path):
    root = tmp_path / "state"
    for name in ("s3/example/blob", "ssm/parameters.json", "dynamodb/items.db"):
        path = root / name
        path.parent.mkdir(parents=True)
        path.write_bytes(b"example")
    return root


def test_offline_roundtrip(state, tmp_path):
    target = tmp_path / "backup"
    backup(state, target)
    verify(target)
    recovered = tmp_path / "restored"
    restore(target, recovered)
    for source in state.rglob("*"):
        if source.is_file():
            assert (recovered / source.relative_to(state)).read_bytes() == source.read_bytes()
    with pytest.raises(FileExistsError):
        restore(target, state)
    with pytest.raises(FileExistsError):
        backup(state, target)


def test_corrupt_backup_never_published(state, tmp_path):
    target = tmp_path / "backup"
    backup(state, target)
    (target / "state" / "dynamodb" / "items.db").write_bytes(b"changed")
    with pytest.raises(ValueError, match="integrity"):
        restore(target, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()


def test_reject_nested_destination_and_symlinks(state, tmp_path):
    with pytest.raises(ValueError):
        backup(state, state / "nested")
    (state / "link").symlink_to(tmp_path)
    with pytest.raises(ValueError):
        backup(state, tmp_path / "backup")
