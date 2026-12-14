"""Verified copies of the entire LocalStack state directory."""

import argparse
import hashlib
import json
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path


class EmptyState(ValueError):
    """No persisted data to back up yet."""


def _inventory(root: Path) -> dict[str, str]:
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"Expected a state directory at {root}")
    hashes = {}
    for directory, folders, files in root.walk(on_error=_raise):
        for name in files:
            path = directory / name
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Unsupported file in state directory: {path}")
            with path.open("rb") as stream:
                hashes[str(path.relative_to(root))] = hashlib.file_digest(
                    stream, "sha256"
                ).hexdigest()
    if not hashes:
        raise EmptyState("Empty state directory")
    return hashes


def _raise(error: OSError) -> None:
    raise error


def _destination(source: Path, target: Path) -> None:
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    if target.resolve().is_relative_to(source.resolve()):
        raise ValueError("Destination must be outside the source directory")
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)


def _copy(source: Path, target: Path, expected: dict[str, str]) -> None:
    shutil.copytree(source, target, symlinks=True)
    target.chmod(0o700)
    if _inventory(target) != expected:
        raise ValueError("Copy failed integrity verification")


def _validate_scheduled_copy(root: Path, hashes: dict[str, str]) -> None:
    """Reject torn snapshot pairs and invalid DynamoDB database copies."""
    for name, digest in hashes.items():
        if name.endswith(".json.mirror") and hashes.get(name.removesuffix(".mirror")) != digest:
            raise ValueError("Snapshot and mirror differ")
        if name.startswith("dynamodb/") and name.endswith(".db"):
            uri = (root / name).as_uri() + "?immutable=1"
            with closing(sqlite3.connect(uri, uri=True)) as database:
                if database.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                    raise ValueError("DynamoDB database integrity check failed")


def backup(source: Path, target: Path, *, scheduled: bool = False) -> None:
    """Publish a verified backup into a new directory after checking the source for changes."""
    _destination(source, target)
    expected = _inventory(source)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / "backup"
        staged.mkdir(mode=0o700)
        _copy(source, staged / "state", expected)
        if _inventory(source) != expected:
            raise ValueError("State changed during backup")
        manifest = {"version": 1, "files": expected}
        if scheduled:
            _validate_scheduled_copy(staged / "state", expected)
            manifest["scheduled"] = target.name
        (staged / "manifest.json").write_text(json.dumps(manifest))
        staged.rename(target)


def verify(source: Path) -> dict[str, str]:
    manifest = json.loads((source / "manifest.json").read_bytes())
    if manifest["version"] != 1:
        raise ValueError("Unsupported backup version")
    if _inventory(source / "state") != manifest["files"]:
        raise ValueError("Backup integrity verification failed")
    return manifest["files"]


def restore(source: Path, target: Path) -> None:
    """Restore into a fresh state directory, leaving any existing volume untouched."""
    _destination(source, target)
    expected = verify(source)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / "state"
        _copy(source / "state", staged, expected)
        staged.rename(target)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    for action in (backup, verify, restore):
        command = commands.add_parser(action.__name__)
        command.set_defaults(action=action)
        command.add_argument("source", type=Path)
        if action != verify:
            command.add_argument("target", type=Path)
    args = vars(parser.parse_args())
    action = args.pop("action")
    action(**args)
    print(f"{action.__name__} completed")


if __name__ == "__main__":
    main()
