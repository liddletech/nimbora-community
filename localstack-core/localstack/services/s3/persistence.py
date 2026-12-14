"""Per-bucket S3 snapshots with separate, immutable object and multipart data."""

import hashlib
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from weakref import WeakKeyDictionary

from localstack import config
from localstack.aws.api import RequestContext
from localstack.aws.api.core import ServiceRequest
from localstack.services.plugins import Service
from localstack.services.s3.models import (
    S3Bucket,
    S3DeleteMarker,
    S3Multipart,
    S3Object,
    S3Part,
    VersionedKeyStore,
    s3_stores,
)
from localstack.services.s3.provider import S3Provider
from localstack.services.s3.storage.ephemeral import EphemeralS3ObjectStore, EphemeralS3StoredObject
from localstack.services.s3.utils import is_bucket_name_valid
from localstack.state.persistence import JsonSnapshot, persist_requests


def _copy_and_hash(source, target) -> str:
    digest = hashlib.sha256()
    while chunk := source.read(1024 * 1024):
        digest.update(chunk)
        target.write(chunk)
    return digest.hexdigest()


def _encode(value: Any) -> Any:
    if isinstance(value, datetime):
        return {"$datetime": [value.isoformat()]}
    if isinstance(value, dict):
        return {key: _encode(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_encode(item) for item in value]
    return value


def _decode(value: Any) -> Any:
    if isinstance(value, dict):
        if value.keys() == {"$datetime"} and isinstance(value["$datetime"], list):
            return datetime.fromisoformat(value["$datetime"][0])
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_decode(item) for item in value]
    return value


def _fields(model, *exclude: str) -> dict:
    return {key: value for key, value in vars(model).items() if key not in exclude}


class BucketSnapshot:
    def __init__(self, directory: Path, storage: EphemeralS3ObjectStore):
        self.name = directory.name
        if not is_bucket_name_valid(self.name) or directory.is_symlink():
            raise ValueError("Invalid snapshot bucket name")
        self.metadata = JsonSnapshot(directory / "metadata.json", service="s3")
        self.directory = directory
        self.storage = storage
        # The provider creates a fresh model for every new object version or uploaded part.
        self.files: WeakKeyDictionary[S3Object | S3Part, str] = WeakKeyDictionary()
        self.committed: set[str] = set()

    def _open(
        self, item: S3Object | S3Part, upload: S3Multipart | None, mode: Literal["r", "w"]
    ) -> EphemeralS3StoredObject:
        if upload is not None:
            return self.storage.get_multipart(self.name, upload).open(item, mode)
        return self.storage.open(self.name, item, mode)

    def _save_data(self, item: S3Object | S3Part, upload: S3Multipart | None = None) -> dict:
        if item not in self.files:
            with (
                self._open(item, upload, "r") as source,
                tempfile.NamedTemporaryFile(dir=self.directory, delete_on_close=False) as target,
            ):
                filename = _copy_and_hash(source, target)
                if target.tell() != item.size:
                    raise ValueError("Unexpected S3 object size")
                target.flush()
                os.fsync(target.fileno())
                target.close()
                os.replace(target.name, self.directory / filename)
            self.files[item] = filename
        return {"fields": vars(item), "file": self.files[item]}

    def _load_data(self, record: dict, upload: S3Multipart | None = None) -> S3Object | S3Part:
        fields = record["fields"]
        item = S3Part(fields["part_number"]) if upload else S3Object(fields["key"])
        vars(item).update(fields)
        filename = record["file"]
        if not re.fullmatch("[a-f0-9]{64}", filename) or (self.directory / filename).is_symlink():
            raise ValueError("Invalid S3 data filename")
        with (
            (self.directory / filename).open("rb") as source,
            self._open(item, upload, "w") as dest,
        ):
            if os.fstat(source.fileno()).st_size != item.size:
                raise ValueError("Unexpected S3 snapshot file size")
            # Restore bytes without recalculating multipart ETags or checksums.
            if _copy_and_hash(source, dest.file) != filename:
                raise ValueError("S3 snapshot checksum mismatch")
            dest.file.seek(0)
            dest.file.internal_last_modified = item.internal_last_modified
        self.files[item] = filename
        self.committed.add(filename)
        return item

    def save(self, bucket: S3Bucket) -> None:
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        objects = [
            {"marker": vars(item)} if isinstance(item, S3DeleteMarker) else self._save_data(item)
            for item in bucket.objects.values(with_versions=True)
        ]
        uploads = [
            {
                "fields": _fields(upload, "object", "parts"),
                "object": vars(upload.object),
                "parts": [self._save_data(part, upload) for part in upload.parts.values()],
            }
            for upload in bucket.multiparts.values()
        ]
        tags = {}
        with s3_stores.lock:
            stores = list(s3_stores[bucket.bucket_account_id].items())
        for region, store in stores:
            regional = {
                arn: values
                for arn, values in store.tags.get_resource_tag_map().items()
                if arn == bucket.bucket_arn or arn.startswith(f"{self.name}/")
            }
            if regional:
                tags[region] = regional

        current = {obj["file"] for obj in objects if "file" in obj}
        current.update(part["file"] for upload in uploads for part in upload["parts"])
        self.metadata.save(
            _encode(
                {
                    "bucket": _fields(bucket, "objects", "multiparts"),
                    "objects": objects,
                    "uploads": uploads,
                    "tags": tags,
                }
            )
        )
        for filename in self.committed - current:
            (self.directory / filename).unlink(missing_ok=True)
        self.committed = current

    def delete(self) -> None:
        # Publish an empty snapshot before unlinking any referenced data.
        self.metadata.save({"deleted": True})
        for filename in self.committed:
            (self.directory / filename).unlink(missing_ok=True)
        self.metadata.mirror.unlink(missing_ok=True)
        self.metadata.path.unlink(missing_ok=True)

    def load(self) -> None:
        data = _decode(self.metadata.load())
        if data is None or data == {"deleted": True}:
            return
        fields = data["bucket"]
        if fields["name"] != self.name:
            raise ValueError("S3 bucket name does not match snapshot directory")
        account = fields["bucket_account_id"]
        bucket = S3Bucket(self.name, account, fields["bucket_region"], fields["owner"])
        vars(bucket).update(fields)
        if bucket.versioning_status:
            bucket.objects = VersionedKeyStore()
        self.storage.create_bucket(self.name)
        for record in data["objects"]:
            if marker := record.get("marker"):
                item = S3DeleteMarker(marker["key"], marker["version_id"])
                vars(item).update(marker)
            else:
                item = self._load_data(record)
            bucket.objects.set(item.key, item)
        for record in data["uploads"]:
            upload = S3Multipart(record["object"]["key"])
            vars(upload).update(record["fields"])
            if not re.fullmatch(r"[A-Za-z0-9_-]+", upload.id):
                raise ValueError("Invalid snapshot upload ID")
            vars(upload.object).update(record["object"])
            for part in record["parts"]:
                item = self._load_data(part, upload)
                upload.parts[str(item.part_number)] = item
            bucket.multiparts[upload.id] = upload

        store = s3_stores[account][bucket.bucket_region]
        store.buckets[self.name] = bucket
        store.global_bucket_map[self.name] = account
        for region, tags in data["tags"].items():
            for arn, values in tags.items():
                s3_stores[account][region].tags.update_tags(arn, values)


def enable_persistence(service: Service, provider: S3Provider) -> None:
    root = Path(config.dirs.data) / "s3"
    snapshots: dict[str, BucketSnapshot] = {}
    directories = {path.parent for path in root.glob("*/metadata.json")}
    directories.update(path.parent for path in root.glob("*/metadata.json.mirror"))
    for directory in directories:
        snapshot = BucketSnapshot(directory, provider._storage_backend)
        snapshot.load()
        snapshots[snapshot.name] = snapshot
    provider.on_after_state_load()

    def save(context: RequestContext, request: ServiceRequest) -> None:
        name = request["Bucket"]
        if context.operation.name == "DeleteBucket":
            if snapshot := snapshots.pop(name, None):
                snapshot.delete()
            return
        if name not in snapshots:
            snapshots[name] = BucketSnapshot(root / name, provider._storage_backend)
        _, bucket = provider._get_cross_account_bucket(context, name)
        snapshots[name].save(bucket)

    table = service.skeleton.dispatch_table
    prefixes = ("Create", "Put", "Post", "Copy", "Delete", "Restore", "Upload", "Abort", "Complete")
    persist_requests(table, {op for op in table if op.startswith(prefixes)}, save)
