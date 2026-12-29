import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/upgrade_policy.py"


def select(tmp_path, candidate, releases):
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text("\n".join(f"## {v}" for v in [candidate, *releases]))
    return subprocess.run(
        [sys.executable, SCRIPT, candidate, "--changelog", changelog],
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    "candidate,previous",
    [
        ("4.21.0-alpha.1", None),
        ("4.21.0-alpha.10", "4.21.0-alpha.9"),
        ("4.21.0-beta.1", "4.21.0-alpha.12"),
        ("4.21.0-rc.1", "4.21.0-beta.2"),
        ("4.21.0", "4.21.0-rc.1"),
    ],
)
def test_bounded_upgrade_sources(tmp_path, candidate, previous):
    releases = ["4.20.0-rc.1", "4.20.0", "4.19.0-beta.1", "4.19.0", "4.18.0"]
    if previous:
        releases.extend(["4.21.0-alpha.1", previous])
    result = select(tmp_path, candidate, releases)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == ["4.19.0", "4.20.0"] + ([previous] if previous else [])


def test_minor_rollover_and_latest_patch(tmp_path):
    result = select(
        tmp_path, "4.22.0-alpha.1", ["4.21.0", "4.21.0-rc.1", "4.20.2", "4.20.10", "4.19.0"]
    )
    assert json.loads(result.stdout) == ["4.20.10", "4.21.0"]


def test_missing_baseline_fails_closed(tmp_path):
    assert select(tmp_path, "4.21.0-alpha.1", ["4.20.0", "4.20.1"]).returncode != 0


@pytest.mark.parametrize(
    "source,target,valid",
    [
        ("4.19.0-beta.1", "4.19.0", True),
        ("4.19.0-beta.1", "4.21.0-alpha.8", True),
        ("4.20.0", "4.20.0", False),
        ("4.20.0", "4.19.0", False),
        ("latest", "4.20.0", False),
        ("4.19.0", "4.20.0;exit", False),
        ("4.19.0", "../main", False),
    ],
)
def test_historical_inputs(source, target, valid):
    result = subprocess.run(
        [sys.executable, SCRIPT, target, "--source", source], capture_output=True
    )
    assert (result.returncode == 0) == valid


def test_historical_workflow_is_manual_and_read_only():
    workflow = yaml.load(
        (ROOT / ".github/workflows/historical-upgrade.yml").read_text(), Loader=yaml.BaseLoader
    )
    assert list(workflow["on"]) == ["workflow_dispatch"]
    assert workflow["permissions"] == {"contents": "read"}
    job = workflow["jobs"]["historical"]
    assert "environment" not in job
    assert job["env"]["SEED_ENCRYPTED"] == "${{ inputs.encrypted && '1' || '0' }}"
    assert all("${{ inputs." not in step.get("run", "") for step in job["steps"])


def test_build_exports_matrix_from_current_candidate(tmp_path):
    workflow = yaml.safe_load((ROOT / ".github/workflows/docker-build.yml").read_text())
    step = next(s for s in workflow["jobs"]["build"]["steps"] if s.get("id") == "version")
    output = tmp_path / "output"
    candidate = workflow["env"]["LOCALSTACK_IMAGE"].split(":")[-1]
    subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        cwd=ROOT,
        env={
            "LOCALSTACK_IMAGE": workflow["env"]["LOCALSTACK_IMAGE"],
            "TAG": f"v{candidate}",
            "GITHUB_OUTPUT": str(output),
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
        },
        check=True,
    )
    values = dict(line.split("=", 1) for line in output.read_text().splitlines())
    assert values["version"] == candidate
    sources = json.loads(values["seeds"])
    assert candidate not in sources
    if candidate == "4.21.0-alpha.11":
        assert sources == ["4.19.0", "4.20.0", "4.21.0-alpha.10"]


def test_skip_unpublished_and_parse_linked_headings(tmp_path):
    result = select(
        tmp_path,
        "4.21.0-beta.1",
        ["4.21.0-alpha.3 (development milestone)", "4.21.0-alpha.2", "[4.20.0](url)", "4.19.0"],
    )
    assert json.loads(result.stdout) == ["4.19.0", "4.20.0", "4.21.0-alpha.2"]
