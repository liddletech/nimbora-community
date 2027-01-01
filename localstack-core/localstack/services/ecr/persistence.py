"""Persist private ECR repository definitions and manifest metadata."""

import json
from datetime import datetime

from moto.core.exceptions import ServiceException
from moto.ecr.models import ECRBackend, Image, ecr_backends

from localstack.services.ecr.provider import DIGEST, MUTATIONS
from localstack.services.plugins import Service
from localstack.state.persistence import persist_moto_backends
from localstack.state.snapshot_io import SnapshotCorrupt


def dump_backend(backend: ECRBackend) -> dict:
    if not backend.repositories:
        return {}
    return {
        "repositories": [
            {
                "name": repo.name,
                "arn": repo.arn,
                "created": repo.created_at.isoformat(),
                "encryption": repo.encryption_configuration,
                "scanning": repo.image_scanning_configuration,
                "mutability": repo.image_tag_mutability,
                "filters": repo.image_tag_mutability_exclusion_filters,
                "policy": repo.policy,
                "lifecycle": repo.lifecycle_policy,
                "tags": backend.tagger.list_tags_for_resource(repo.arn)["tags"],
                "images": [
                    {
                        "manifest": image.image_manifest,
                        "media": image.image_manifest_media_type,
                        "digest": image.image_digest,
                        "pushed": image.image_pushed_at,
                        "tags": list(image.image_tags),
                    }
                    for image in repo.images
                ],
            }
            for repo in backend.repositories.values()
        ]
    }


def _restore(backend: ECRBackend, data: dict) -> None:
    for item in data["repositories"]:
        if (
            not isinstance(item["tags"], list)
            or not isinstance(item["encryption"], dict)
            or type(item["scanning"]["scanOnPush"]) is not bool
        ):
            raise ValueError
        repo = backend.create_repository(
            item["name"],
            None,
            item["encryption"],
            item["scanning"],
            item["mutability"],
            item["tags"],
            item["filters"],
        )
        if repo.arn != item["arn"]:
            raise ValueError
        repo.created_at = datetime.fromisoformat(item["created"])
        if item["policy"] is not None:
            backend.set_repository_policy(repo.registry_id, repo.name, item["policy"])
        if item["lifecycle"] is not None:
            backend.put_lifecycle_policy(repo.registry_id, repo.name, item["lifecycle"])
        seen = set()
        for record in item["images"]:
            tags = record["tags"]
            if (
                not isinstance(tags, list)
                or not all(isinstance(tag, str) and tag for tag in tags)
                or len(set(tags)) != len(tags)
                or seen.intersection(tags)
                or not DIGEST.fullmatch(record["digest"])
                or type(record["pushed"]) is not int
                or not isinstance(record["media"], str)
                or not isinstance(json.loads(record["manifest"]), dict)
            ):
                raise ValueError
            seen.update(tags)
            image = Image(
                backend.account_id,
                tags[-1] if tags else None,
                record["manifest"],
                repo.name,
                record["media"],
                record["digest"],
            )
            image.image_tags = tags.copy()
            image.image_pushed_at = record["pushed"]
            repo.images.append(image)
    if dump_backend(backend) != data:
        raise ValueError


def load_backend(backend: ECRBackend, data: dict) -> None:
    restored = ECRBackend(backend.region_name, backend.account_id)
    try:
        _restore(restored, data)
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, ServiceException) as exc:
        raise SnapshotCorrupt("Invalid ECR snapshot") from exc
    backend.repositories = restored.repositories
    backend.tagger = restored.tagger


def enable_persistence(service: Service) -> None:
    persist_moto_backends(
        service.skeleton.dispatch_table, MUTATIONS, "ecr", ecr_backends, dump_backend, load_backend
    )
