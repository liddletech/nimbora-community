from io import BytesIO

import pytest

from localstack.services.s3 import persistence
from localstack.services.s3.models import S3Bucket, S3Object, S3Store
from localstack.services.s3.persistence import BucketSnapshot
from localstack.services.s3.storage.ephemeral import EphemeralS3ObjectStore
from localstack.services.stores import AccountRegionBundle


@pytest.fixture
def saved_bucket(tmp_path, monkeypatch, state_account_id, state_region_name):
    stores = AccountRegionBundle("s3", S3Store)
    monkeypatch.setattr(persistence, "s3_stores", stores)
    bucket = S3Bucket("example-bucket", state_account_id, state_region_name, {})
    storage = EphemeralS3ObjectStore(str(tmp_path / "runtime"))
    storage.create_bucket(bucket.name)
    snapshot = BucketSnapshot(tmp_path / "state" / bucket.name, storage)
    try:
        for key in ("../outside", "other"):
            item = S3Object(key)
            with storage.open(bucket.name, item, "w") as target:
                target.write(BytesIO(b"shared"))
            bucket.objects.set(key, item)
        snapshot.save(bucket)
        yield snapshot, bucket
    finally:
        storage.close()


def test_shared_bytes_survive_until_last_reference(saved_bucket):
    snapshot, bucket = saved_bucket
    (filename,) = snapshot.committed
    path = snapshot.directory / filename
    assert path.read_bytes() == b"shared"
    inode = path.stat().st_ino
    bucket.objects.pop("../outside")
    snapshot.save(bucket)
    assert path.stat().st_ino == inode
    bucket.objects.pop("other")
    snapshot.save(bucket)
    assert not path.exists()


def test_changed_bytes_rejected_before_bucket_registration(saved_bucket, tmp_path):
    snapshot, bucket = saved_bucket
    (filename,) = snapshot.committed
    (snapshot.directory / filename).write_bytes(b"broken")
    storage = EphemeralS3ObjectStore(str(tmp_path / "new-runtime"))
    try:
        with pytest.raises(ValueError, match="checksum mismatch"):
            BucketSnapshot(snapshot.directory, storage).load()
        store = persistence.s3_stores[bucket.bucket_account_id][bucket.bucket_region]
        assert bucket.name not in store.global_bucket_map
    finally:
        storage.close()


def test_failed_metadata_commit_preserves_previous_bytes(saved_bucket, monkeypatch):
    snapshot, bucket = saved_bucket
    previous = snapshot.metadata.path.read_bytes()
    (filename,) = snapshot.committed
    bucket.objects.pop("../outside")
    bucket.objects.pop("other")

    def fail_save(state):
        raise OSError("disk full")

    monkeypatch.setattr(snapshot.metadata, "save", fail_save)
    with pytest.raises(OSError, match="disk full"):
        snapshot.save(bucket)
    assert snapshot.metadata.path.read_bytes() == previous
    assert (snapshot.directory / filename).read_bytes() == b"shared"
