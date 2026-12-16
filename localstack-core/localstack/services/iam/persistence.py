"""IAM identities are global within each account and partition."""

from datetime import datetime
from pathlib import Path

from moto.core.base_backend import BackendDict
from moto.iam.models import (
    AWSManagedPolicy,
    Group,
    IAMBackend,
    InstanceProfile,
    ManagedPolicy,
    PolicyVersion,
    Role,
    User,
)

from localstack import config
from localstack.services.plugins import Service
from localstack.state import StateVisitor
from localstack.state.persistence import JsonSnapshot, persist_mutations, service_snapshot

MUTATIONS = {
    "CreateUser",
    "UpdateUser",
    "DeleteUser",
    "TagUser",
    "UntagUser",
    "CreateGroup",
    "UpdateGroup",
    "DeleteGroup",
    "AddUserToGroup",
    "RemoveUserFromGroup",
    "CreateRole",
    "UpdateRole",
    "UpdateRoleDescription",
    "DeleteRole",
    "TagRole",
    "UntagRole",
    "UpdateAssumeRolePolicy",
    "CreateServiceLinkedRole",
    "DeleteServiceLinkedRole",
    "CreatePolicy",
    "DeletePolicy",
    "TagPolicy",
    "UntagPolicy",
    "CreatePolicyVersion",
    "DeletePolicyVersion",
    "SetDefaultPolicyVersion",
    "CreateInstanceProfile",
    "DeleteInstanceProfile",
    "AddRoleToInstanceProfile",
    "RemoveRoleFromInstanceProfile",
    "TagInstanceProfile",
    "UntagInstanceProfile",
    "CreateAccessKey",
    "UpdateAccessKey",
    "DeleteAccessKey",
    "PutUserPermissionsBoundary",
    "DeleteUserPermissionsBoundary",
    "PutRolePermissionsBoundary",
    "DeleteRolePermissionsBoundary",
    *(
        f"{action}{kind}Policy"
        for action in ("Put", "Delete", "Attach", "Detach")
        for kind in ("User", "Role", "Group")
    ),
}


def _identity(backend: IAMBackend, obj: User | Group | Role) -> dict:
    return {
        "name": obj.name,
        "id": obj.id,
        "path": obj.path,
        "created": obj.create_date.isoformat(),
        "inline": obj.policies,
        "attached": [
            arn
            for arn, policy in obj.managed_policies.items()
            if backend.managed_policies.get(arn) is policy
        ],
    }


def _serialize(backend: IAMBackend, encrypted: bool) -> dict:
    users = []
    for user in backend.users.values():
        record = dict(
            **_identity(backend, user),
            region=user.region_name,
            tags=backend.list_user_tags(user.name),
            boundary=getattr(user, "permissions_boundary", None),
        )
        # Only permanent user keys may enter an encrypted snapshot. Never store STS sessions.
        if encrypted:
            record["keys"] = [
                {
                    "id": k.access_key_id,
                    "secret": k.secret_access_key,
                    "status": k.status,
                    "created": k.create_date.isoformat(),
                }
                for k in user.access_keys
            ]
        users.append(record)
    return {
        "users": users,
        "groups": [
            dict(
                **_identity(backend, g),
                users=[u.name for u in g.users if backend.users.get(u.name) is u],
            )
            for g in backend.groups.values()
        ],
        "roles": [
            dict(
                **_identity(backend, r),
                trust=r.assume_role_policy_document,
                boundary=r.permissions_boundary_arn,
                description=r.description,
                tags=r.tags,
                duration=r.max_session_duration,
                linked=r._linked_service,
                linked_arn=getattr(r, "service_linked_role_arn", None),
            )
            for r in backend.roles.values()
        ],
        "profiles": [
            {
                "id": p.id,
                "name": p.name,
                "path": p.path,
                "tags": p.tags,
                "created": p.create_date.isoformat(),
                "roles": [r.id for r in p.roles],
            }
            for p in backend.instance_profiles.values()
        ],
        "policies": [
            {
                "id": p.id,
                "name": p.name,
                "path": p.path,
                "tags": p.tags,
                "description": p.description,
                "created": p.create_date.isoformat(),
                "updated": p.update_date.isoformat(),
                "default": p.default_version_id,
                "next_version": p.next_version_num,
                "versions": [
                    {
                        "id": v.version_id,
                        "document": v.document,
                        "created": v.create_date.isoformat(),
                    }
                    for v in p.versions
                ],
            }
            for p in backend.managed_policies.values()
            if not isinstance(p, AWSManagedPolicy)
        ],
    }


def _restore(backend: IAMBackend, state: dict, encrypted: bool) -> None:
    account, partition = backend.account_id, backend.region_name
    for data in state["policies"]:
        policy = ManagedPolicy(
            data["name"],
            account,
            partition,
            description=data["description"],
            path=data["path"],
            tags=data["tags"],
            default_version_id=data["default"],
            create_date=datetime.fromisoformat(data["created"]),
            update_date=datetime.fromisoformat(data["updated"]),
        )
        policy.id = data["id"]
        policy.next_version_num = data["next_version"]
        policy.versions = [
            PolicyVersion(
                policy.arn,
                v["document"],
                v["id"] == data["default"],
                v["id"],
                datetime.fromisoformat(v["created"]),
            )
            for v in data["versions"]
        ]
        policy.document = next(v.document for v in policy.versions if v.is_default)
        backend.managed_policies[policy.arn] = policy

    def restore_identity(obj: User | Role | Group, record: dict) -> None:
        obj.id = record["id"]
        obj.create_date = datetime.fromisoformat(record["created"])
        obj.policies = record["inline"]
        for arn in record["attached"]:
            backend.managed_policies[arn].attach_to(obj)

    for data in state["users"]:
        user = backend.create_user(data["region"], data["name"], data["path"], data["tags"])
        restore_identity(user, data)
        if data["boundary"]:
            user.permissions_boundary = data["boundary"]
        if encrypted:
            for item in data.get("keys", []):
                key = user.create_access_key(prefix=item["id"][:4], status=item["status"])
                key.access_key_id = item["id"]
                key.secret_access_key = item["secret"]
                key.create_date = datetime.fromisoformat(item["created"])
                backend.access_keys[key.access_key_id] = key

    for data in state["groups"]:
        group = backend.create_group(data["name"], data["path"])
        restore_identity(group, data)
        group.users = [backend.users[name] for name in data["users"]]

    for data in state["roles"]:
        role = Role(
            account,
            partition,
            data["id"],
            data["name"],
            data["trust"],
            data["path"],
            data["boundary"],
            data["description"],
            data["tags"],
            data["duration"],
            data["linked"],
        )
        restore_identity(role, data)
        if data["linked_arn"]:
            role.service_linked_role_arn = data["linked_arn"]
        backend.roles[role.id] = role

    for data in state["profiles"]:
        profile = InstanceProfile(
            account,
            partition,
            data["id"],
            data["name"],
            data["path"],
            [backend.roles[r] for r in data["roles"]],
            data["tags"],
        )
        profile.create_date = datetime.fromisoformat(data["created"])
        backend.instance_profiles[profile.name] = profile


class IamPersistence(StateVisitor):
    def __init__(self, snapshot: JsonSnapshot):
        self.snapshot = snapshot

    def visit(self, state_container: BackendDict) -> None:
        self.backends = state_container
        for account, partitions in (self.snapshot.load() or {}).items():
            for partition, state in partitions.items():
                _restore(self.backends[account][partition], state, self.snapshot.encrypted)

    def save(self) -> None:
        state = {}
        for account, partitions in list(self.backends.items()):
            for partition, backend in list(partitions.items()):
                data = _serialize(backend, self.snapshot.encrypted)
                if any(data.values()):
                    state.setdefault(account, {})[partition] = data
        self.snapshot.save(state)


def enable_persistence(service: Service) -> None:
    visitor = IamPersistence(service_snapshot(Path(config.dirs.data) / "iam" / "state.json"))
    service.accept_state_visitor(visitor)
    persist_mutations(service.skeleton.dispatch_table, MUTATIONS, visitor.save)
