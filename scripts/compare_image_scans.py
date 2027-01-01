"""Compare Trivy package findings from two images scanned with the same databases."""

import argparse
import json
from collections import Counter
from pathlib import Path

Finding = tuple[str, str, str, str]


def findings(path: Path) -> Counter[Finding]:
    results = json.loads(path.read_text())["Results"]
    if not any(result.get("Packages") for result in results):
        raise ValueError(f"{path} has no package inventory")
    # A version bump alone does not resolve an advisory. Count duplicate installations.
    return Counter(
        (
            item.get("Severity") or "UNKNOWN",
            result["Type"],
            item["PkgName"],
            item["VulnerabilityID"],
        )
        for result in results
        for item in result.get("Vulnerabilities", [])
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    before, after = findings(args.baseline), findings(args.candidate)
    removed, added, retained = before - after, after - before, before & after
    print("| Severity | Before | After | Removed | Added | Retained |")
    print("| --- | ---: | ---: | ---: | ---: | ---: |")
    for level in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"):
        counts = [
            sum(count for key, count in group.items() if key[0] == level)
            for group in (before, after, removed, added, retained)
        ]
        print("| " + level, *counts, sep=" | ", end=" |\n")

    for level in ("CRITICAL", "HIGH"):
        if not any(key[0] == level for key in before.keys() | after.keys()):
            continue
        print(f"\n### {level}\n")
        print("| Type | Package | Advisory | Removed | Added | Retained |")
        print("| --- | --- | --- | ---: | ---: | ---: |")
        for key in sorted(before.keys() | after.keys()):
            if key[0] == level:
                _, kind, package, advisory = key
                print(
                    f"| {kind} | {package} | {advisory} | "
                    f"{removed[key]} | {added[key]} | {retained[key]} |"
                )


if __name__ == "__main__":
    main()
