"""Reconcile the published 4.21.0 Trivy SARIF with its roadmap and an image rescan."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLISHED_SHA256 = "19f2f5fc101d5c314e7ebf355f051579a49d2902167b93398cebfe8eafb5734d"
Finding = tuple[str, str, str, str, str]
COLUMNS = ("severity", "advisory", "package", "version", "location")


def read_published(path: Path) -> dict:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != PUBLISHED_SHA256:
        raise ValueError("Published 4.21.0 SARIF checksum mismatch")
    return json.loads(data)


def findings(report: dict) -> Counter[Finding]:
    result = Counter()
    for run in report["runs"]:
        for item in run["results"]:
            fields = dict(
                line.split(": ", 1) for line in item["message"]["text"].splitlines() if ": " in line
            )
            for key in ("Severity", "Package", "Installed Version"):
                if not fields.get(key):
                    raise ValueError(f"Missing {key} in {item['ruleId']}")
            severity = fields["Severity"]
            if severity not in {"CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"}:
                raise ValueError(f"Unknown severity {severity}")
            if severity in {"HIGH", "CRITICAL"}:
                location = item["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
                result[
                    severity,
                    item["ruleId"],
                    fields["Package"],
                    fields["Installed Version"],
                    location,
                ] += 1
    if not result:
        raise ValueError("No high or critical results for the pinned 4.21.0 image")
    return result


def issue_map(roadmap: str, occurrences: Counter | None = None) -> dict[str, tuple[int, str]]:
    section = roadmap.split("### 4.21.0 security inventory", 1)[1].split("\n## ", 1)[0]
    mapping = {}
    for line in section.splitlines():
        if not line.startswith("| [`"):
            continue
        _, link, count, ids, _ = line.split("|")
        family = link.split("`")[1]
        number = int(link.rstrip().removesuffix(")").split("/issues/")[1])
        advisories = ids.strip().split(", ")
        for advisory in advisories:
            if advisory in mapping:
                raise ValueError(f"Duplicate issue assignment for {advisory}")
            mapping[advisory] = (number, family)
        if occurrences is not None and sum(occurrences[cve] for cve in advisories) != int(count):
            raise ValueError(f"Wrong occurrence count for {family}")
    return mapping


def reconcile(published: Counter[Finding], current: Counter[Finding], roadmap: str) -> dict:
    mapping = issue_map(roadmap, Counter(row[1] for row in published.elements()))
    if {row[1] for row in published} != set(mapping):
        raise ValueError("Roadmap advisories differ from published findings")
    inventory = []
    for row in sorted(published.elements()):
        issue, family = mapping[row[1]]
        inventory.append(dict(zip(COLUMNS, row, strict=True), issue=issue, family=family))
    return {
        "published": inventory,
        "only_in_rescan": [
            dict(zip(COLUMNS, row, strict=True)) for row in sorted((current - published).elements())
        ],
        "only_in_release": [
            dict(zip(COLUMNS, row, strict=True)) for row in sorted((published - current).elements())
        ],
    }


def verify_inventory(scan: dict, image_id: str, rows: list[dict]) -> None:
    if scan["Metadata"]["ImageID"] != image_id:
        raise ValueError("Unexpected image ID in Trivy inventory")
    families = {
        (package["Name"], package.get("SrcName") or package["Name"])
        for result in scan["Results"]
        for package in result.get("Packages", [])
    }
    for row in rows:
        if (row["package"], row["family"]) not in families:
            raise ValueError(f"Missing or mismatched package family for {row['package']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    published = findings(read_published(folder / "published.sarif"))
    current = findings(json.loads((folder / "trivy.sarif").read_text()))
    report = reconcile(published, current, (ROOT / "ROADMAP.md").read_text())
    report["scanner"] = json.loads((folder / "scanner.json").read_text())
    report["image"] = (folder / "image.txt").read_text().splitlines()
    verify_inventory(
        json.loads((folder / "trivy.json").read_text()),
        report["image"][0].split()[1],
        report["published"],
    )
    (folder / "baseline.json").write_text(json.dumps(report, indent=2) + "\n")
    print(
        f"Published baseline: {published.total()} occurrences across {len({row[1] for row in published})} advisories"
    )
    print(
        f"Only in rescan: {len(report['only_in_rescan'])}, only in release: {len(report['only_in_release'])}"
    )
    print(f"Review {folder / 'baseline.json'} for issue assignments and advisory drift.")


if __name__ == "__main__":
    main()
