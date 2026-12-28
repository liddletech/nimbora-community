import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/compare_image_scans.py"


def test_scan_comparison_counts_duplicate_packages_and_version_changes(tmp_path):
    def write_report(name, ids):
        path = tmp_path / name
        result = {
            "Type": "python-pkg",
            "Packages": [{"Name": "example"}],
            "Vulnerabilities": [
                {
                    "PkgName": "example",
                    "InstalledVersion": name,
                    "Severity": "HIGH",
                    "VulnerabilityID": advisory,
                }
                for advisory in ids
            ],
        }
        path.write_text(json.dumps({"Results": [result]}))
        return path

    before = write_report("1.0", ["first", "first", "second"])
    after = write_report("2.0", ["first", "third"])
    report = subprocess.check_output([sys.executable, SCRIPT, before, after], text=True)
    assert "| HIGH | 3 | 2 | 2 | 1 | 1 |" in report
    assert "| python-pkg | example | first | 1 | 0 | 1 |" in report
    assert "| python-pkg | example | third | 0 | 1 | 0 |" in report


def test_scan_comparison_rejects_empty_inventory(tmp_path):
    empty = tmp_path / "empty.json"
    empty.write_text('{"Results": []}')
    result = subprocess.run([sys.executable, SCRIPT, empty, empty], capture_output=True, text=True)
    assert result.returncode != 0
    assert "package inventory" in result.stderr
