"""Select required upgrade sources or validate a manual historical pair."""

import argparse
import json
import re
from pathlib import Path

from release_metadata import TAG

PHASES = ("alpha", "beta", "rc", None)
STABLE = PHASES.index(None)


def version(tag: str) -> tuple[int, int, int, int, int]:
    match = TAG.fullmatch("v" + tag)
    if not match or len(tag) > 128:
        raise ValueError(f"Expected an exact image version, got {tag!r}")
    major, minor, patch = map(int, match["base"].split("."))
    phase = PHASES.index(match["phase"])
    return major, minor, patch, phase, int(match["sequence"] or 0)


def sources(target: str, changelog: str) -> list[str]:
    candidate = version(target)
    releases = {}
    for heading in re.findall(r"^## (.+)$", changelog, re.MULTILINE):
        tag = heading.partition(" ")[0].removeprefix("[").partition("]")[0]
        if TAG.fullmatch("v" + tag) and "development milestone" not in heading:
            releases[version(tag)] = tag
    if candidate not in releases:
        raise ValueError("Missing candidate changelog entry")
    stable = {}
    previous = None
    for key, tag in sorted(releases.items()):
        if key >= candidate:
            break
        if key[:2] < candidate[:2] and key[3] == STABLE:
            stable[key[:2]] = tag
        elif key[:3] == candidate[:3] and key[3] < STABLE:
            previous = tag
    if len(stable) < 2:
        raise ValueError("Two distinct earlier stable minor releases are required")
    return list(stable.values())[-2:] + ([previous] if previous else [])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target")
    parser.add_argument("--source", help="Validate an optional historical source instead")
    parser.add_argument("--changelog", type=Path, default=Path("CHANGELOG.md"))
    args = parser.parse_args()
    try:
        if args.source is not None:
            if version(args.source) >= version(args.target):
                raise ValueError("Source must precede target")
        else:
            print(json.dumps(sources(args.target, args.changelog.read_text())))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
