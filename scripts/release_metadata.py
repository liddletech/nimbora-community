"""Validate release tags and check the Trivy report before packaging an image."""

import argparse
import json
import re
from pathlib import Path

NUMBER = r"(?:0|[1-9][0-9]*)"
TAG = re.compile(
    rf"v(?P<base>{NUMBER}\.{NUMBER}\.{NUMBER})"
    r"(?:-(?P<phase>alpha|beta|rc)\.(?P<sequence>[1-9][0-9]*))?"
)


def check_report(path: Path) -> None:
    results = json.loads(path.read_text())["Results"]
    if not any(result.get("Packages") for result in results):
        raise SystemExit("Cannot release without an image package inventory")
    critical = sum(
        finding["Severity"] == "CRITICAL"
        for result in results
        for finding in result.get("Vulnerabilities", [])
    )
    if critical:
        raise SystemExit(f"Release blocked by {critical} critical vulnerability findings")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--dockerfile", type=Path)
    args = parser.parse_args()
    match = TAG.fullmatch(args.tag)
    if not match or len(args.tag) > 129:
        raise SystemExit("Expected vX.Y.Z or vX.Y.Z-{alpha,beta,rc}.N")
    runtime = match["base"]
    if phase := match["phase"]:
        runtime += {"alpha": "a", "beta": "b", "rc": "rc"}[phase] + match["sequence"]
    if args.dockerfile:
        if (
            f"ARG LOCALSTACK_BUILD_VERSION={runtime}"
            not in args.dockerfile.read_text().splitlines()
        ):
            raise SystemExit("Tag does not match the Dockerfile build version")
    if args.report:
        check_report(args.report)
    print(f"version={args.tag[1:]}")
    print(f"runtime={runtime}")
    print(f"prerelease={str(bool(phase)).lower()}")


if __name__ == "__main__":
    main()
