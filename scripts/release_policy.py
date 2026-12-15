"""Validate pull request routes for Nimbora-Community releases."""

import re
import sys

NUMBER = r"(?:0|[1-9][0-9]*)"
VERSION = rf"{NUMBER}\.{NUMBER}\.{NUMBER}"


def allowed(base: str, head: str, repo: str, source: str, author: str) -> bool:
    internal = repo == source
    if base == "main":
        return internal and bool(re.fullmatch(rf"(release|hotfix)/{VERSION}", head))

    release = re.fullmatch(rf"release/({VERSION})", base)
    if not release:
        return False
    if head == "main":
        return internal  # Bring stable hotfixes into the active release.
    if head.startswith("dependabot/"):
        return internal and author == "dependabot[bot]"

    version = re.escape(release[1])
    return bool(re.fullmatch(rf"feature/{version}-(alpha|beta|rc)\.[1-9][0-9]*", head))


if __name__ == "__main__":
    # Reserve exit code 3 for a rejected route so execution errors always fail CI.
    sys.exit(0 if allowed(*sys.argv[1:]) else 3)
