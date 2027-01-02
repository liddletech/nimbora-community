import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
baseline = runpy.run_path(str(ROOT / "scripts/security_baseline.py"))


def report(*paths):
    return {
        "runs": [
            {
                "results": [
                    {
                        "ruleId": "CVE-EXAMPLE",
                        "message": {"text": "Package: demo\nInstalled Version: 1\nSeverity: HIGH"},
                        "locations": [{"physicalLocation": {"artifactLocation": {"uri": path}}}],
                    }
                    for path in paths
                ]
            }
        ]
    }


def test_tracks_locations_and_duplicate_occurrences():
    before = baseline["findings"](report("system", "app", "app"))
    after = baseline["findings"](report("system", "other", "app"))
    assert list((before - after).elements()) == [("HIGH", "CVE-EXAMPLE", "demo", "1", "app")]
    assert list((after - before).elements()) == [("HIGH", "CVE-EXAMPLE", "demo", "1", "other")]


def test_reject_missing_severity():
    data = report("app")
    data["runs"][0]["results"][0]["message"]["text"] = "Package: demo"
    with pytest.raises(ValueError, match="Severity"):
        baseline["findings"](data)


def test_reject_modified_release_asset(tmp_path):
    asset = tmp_path / "published.sarif"
    asset.write_text("{}")
    with pytest.raises(ValueError, match="checksum"):
        baseline["read_published"](asset)


def test_roadmap_inventory_is_complete():
    mapping = baseline["issue_map"]((ROOT / "ROADMAP.md").read_text())
    assert len(mapping) == 25
    assert {i for i, _ in mapping.values()} == set(range(60, 73))
    assert mapping["CVE-2026-144963"] == (67, "docutils")


def test_duplicate_issue_assignment_fails():
    roadmap = (ROOT / "ROADMAP.md").read_text()
    with pytest.raises(ValueError, match="Duplicate"):
        baseline["issue_map"](roadmap.replace("CVE-2025-47273", "CVE-2026-144963", 1))


def test_reconcile_keeps_original_issue_when_advisories_change():
    roadmap = """### 4.21.0 security inventory
| [`demo`](https://github.com/liddletech/nimbora-community/issues/60) | 2 | CVE-EXAMPLE |
"""
    released = baseline["findings"](report("app", "system"))
    updated = report("app", "system")
    updated["runs"][0]["results"][0]["ruleId"] = "CVE-NEW"
    current = baseline["findings"](updated)
    result = baseline["reconcile"](released, current, roadmap)
    assert [row["issue"] for row in result["published"]] == [60, 60]
    assert [row["advisory"] for row in result["only_in_rescan"]] == ["CVE-NEW"]
    assert [row["location"] for row in result["only_in_release"]] == ["app"]
    with pytest.raises(ValueError, match="Wrong occurrence count"):
        baseline["reconcile"](released, current, roadmap.replace("| 2 |", "| 1 |"))


def test_empty_baseline_is_not_a_clean_scan():
    with pytest.raises(ValueError, match="No high or critical"):
        baseline["findings"](report())


def test_inventory_checks_image_and_source_family():
    scan = {
        "Metadata": {"ImageID": "image"},
        "Results": [{"Packages": [{"Name": "login", "SrcName": "util-linux"}]}],
    }
    rows = [{"package": "login", "family": "util-linux"}]
    check = baseline["verify_inventory"]
    check(scan, "image", rows)
    with pytest.raises(ValueError, match="image ID"):
        check(scan, "wrong", rows)
    with pytest.raises(ValueError, match="package family"):
        check(scan, "image", [{"package": "login", "family": "other"}])
    with pytest.raises(ValueError, match="package family"):
        check(scan, "image", [{"package": "missing", "family": "other"}])
