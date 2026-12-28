"""Persist Lambda definitions. The S3 adapter owns the deployment archives."""

from dataclasses import asdict, fields
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from localstack import config
from localstack.aws.api.lambda_ import State, StateReasonCode
from localstack.services.lambda_.event_source_mapping.persistence import (
    dump_mappings,
    read_mappings,
)
from localstack.services.lambda_.invocation import lambda_models as m
from localstack.services.lambda_.invocation.models import LambdaStore, lambda_stores
from localstack.services.plugins import Service
from localstack.state.persistence import RegionalSnapshot, persist_mutations, service_snapshot

if TYPE_CHECKING:
    from localstack.services.lambda_.provider import LambdaProvider

MUTATIONS = {
    "CreateEventSourceMapping",
    "UpdateEventSourceMapping",
    "DeleteEventSourceMapping",
    "CreateFunction",
    "UpdateFunctionCode",
    "UpdateFunctionConfiguration",
    "DeleteFunction",
    "PublishVersion",
    "CreateAlias",
    "UpdateAlias",
    "DeleteAlias",
    "AddPermission",
    "RemovePermission",
    "TagResource",
    "UntagResource",
    "PutFunctionConcurrency",
    "DeleteFunctionConcurrency",
    "PutFunctionRecursionConfig",
}


def _archive(code: m.S3Code | None) -> dict | None:
    if code:
        return {f.name: getattr(code, f.name) for f in fields(code) if not f.name.startswith("_")}


def _configuration(cfg: m.VersionFunctionConfiguration) -> dict:
    # Locks and transient runtime status must never enter the snapshot.
    data = {
        f.name: getattr(cfg, f.name)
        for f in fields(cfg)
        if f.name not in {"code", "layers", "state", "last_update"}
    }
    for key in ("ephemeral_storage", "vpc_config", "image", "image_config"):
        if data[key] is not None:
            data[key] = asdict(data[key])
    data["code"] = _archive(cfg.code)
    data["layers"] = [
        {
            **{
                f.name: getattr(layer, f.name)
                for f in fields(layer)
                if f.name not in {"code", "policy"}
            },
            "code": _archive(layer.code),
        }
        for layer in cfg.layers
    ]
    return data


def dump_store(store: LambdaStore, workers: dict | None = None) -> dict:
    result = {}
    for name, fn in list(store.functions.items()):
        with fn.lock:
            versions = {
                q: _configuration(v.config)
                for q, v in list(fn.versions.items())
                if v.config.state.state != State.Deleting
                and not v.config.capacity_provider_config
                and not isinstance(v.config.code, m.HotReloadingCode)
                and not any(isinstance(layer.code, m.HotReloadingCode) for layer in v.config.layers)
            }
            if "$LATEST" not in versions:
                continue
            aliases = {
                key: asdict(alias)
                for key, alias in fn.aliases.items()
                if alias.function_version in versions
            }
            result[name] = {
                "versions": versions,
                "aliases": aliases,
                "next_version": fn.next_version,
                "permissions": {
                    q: asdict(p.policy)
                    for q, p in fn.permissions.items()
                    if q in versions or q in aliases
                },
                "tags": store.tags.get_tags(fn.latest().id.unqualified_arn()),
                "reserved_concurrent_executions": fn.reserved_concurrent_executions,
                "recursive_loop": fn.recursive_loop,
                "code_signing_config_arn": fn.code_signing_config_arn,
            }
    dump_mappings(store, result, workers)
    return result


def load_store(store: LambdaStore, data: dict) -> None:
    mappings = read_mappings(data, store._account_id, store._region_name)
    archives = {}

    def archive(record: dict | None) -> m.S3Code | None:
        if record is None:
            return None
        code = m.S3Code(**record)
        # These fields form the local extraction directory.
        for part in (code.s3_bucket, code.id):
            if not part or part in (".", "..") or Path(part).name != part:
                raise ValueError("Invalid Lambda archive path")
        return archives.setdefault((code.s3_bucket, code.id), code)

    for name, record in data.items():
        fn = m.Function(
            name,
            next_version=record["next_version"],
            reserved_concurrent_executions=record["reserved_concurrent_executions"],
            recursive_loop=record["recursive_loop"],
            code_signing_config_arn=record["code_signing_config_arn"],
        )
        for qualifier, raw in record["versions"].items():
            identifier = m.VersionIdentifier(name, qualifier, store._region_name, store._account_id)
            cfg = raw.copy()
            revision = cfg.pop("revision_id")
            cfg["code"] = archive(cfg["code"])
            cfg["layers"] = [
                m.LayerVersion(**{**layer, "code": archive(layer["code"])})
                for layer in cfg["layers"]
            ]
            for key, model in (
                ("ephemeral_storage", m.LambdaEphemeralStorage),
                ("vpc_config", m.VpcConfig),
                ("image", m.ImageCode),
                ("image_config", m.ImageConfig),
            ):
                if cfg[key] is not None:
                    cfg[key] = model(**cfg[key])
            configuration = m.VersionFunctionConfiguration(
                **cfg, state=m.VersionState(State.Pending, StateReasonCode.Creating)
            )
            object.__setattr__(configuration, "revision_id", revision)
            fn.versions[qualifier] = m.FunctionVersion(identifier, configuration)
        for key, raw in record["aliases"].items():
            alias = raw.copy()
            revision = alias.pop("revision_id")
            if routing := alias["routing_configuration"]:
                alias["routing_configuration"] = m.AliasRoutingConfig(**routing)
            fn.aliases[key] = m.VersionAlias(**alias)
            object.__setattr__(fn.aliases[key], "revision_id", revision)
        fn.permissions = {
            q: m.FunctionResourcePolicy(m.ResourcePolicy(**policy))
            for q, policy in record["permissions"].items()
        }
        store.functions[name] = fn
        store.tags.update_tags(fn.latest().id.unqualified_arn(), record["tags"])

    for uid, (mapping, tags) in mappings.items():
        store.event_source_mappings[uid] = mapping
        store.tags.update_tags(mapping["EventSourceMappingArn"], tags)


def enable_persistence(service: Service, provider: "LambdaProvider") -> None:
    state = RegionalSnapshot(
        service_snapshot(Path(config.dirs.data) / "lambda" / "state.json"),
        lambda_stores,
        partial(dump_store, workers=provider.esm_workers),
        load_store,
    )
    state.load()
    persist_mutations(service.skeleton.dispatch_table, MUTATIONS, state.save)
    for _, _, store in lambda_stores.iter_stores():
        for fn in store.functions.values():
            for version in list(fn.versions.values()):
                provider.lambda_service.create_function_version(version)
        for mapping in store.event_source_mappings.values():
            provider.restore_event_source_mapping(mapping)
