import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

POLICY = Path(__file__).resolve().parents[2] / "scripts" / "release_policy.py"


@pytest.mark.parametrize(
    "base,head,internal,author,allowed",
    [
        ("main", "release/4.17.0", True, "owner", True),
        ("main", "hotfix/4.16.1", True, "owner", True),
        ("main", "release/4.17.0", False, "owner", False),
        ("main", "release/4.17.0-rc.1", True, "owner", False),
        ("main", "feature/4.17.0-alpha.1", True, "owner", False),
        ("main", "dependabot/docker/python", True, "dependabot[bot]", False),
        ("release/4.17.0", "feature/4.17.0-alpha.1", False, "contributor", True),
        ("release/4.17.0", "feature/4.17.0-beta.2", True, "owner", True),
        ("release/4.17.0", "feature/4.17.0-rc.1", True, "owner", True),
        ("release/4.17.0", "feature/4.18.0-alpha.1", True, "owner", False),
        ("release/4.17.0", "feature/4.17.0-rc.0", True, "owner", False),
        ("release/4.17.0", "dependabot/docker/python", True, "dependabot[bot]", True),
        ("release/4.17.0", "dependabot/docker/python", True, "contributor", False),
        ("release/4.17.0", "main", True, "owner", True),
        ("release/4.17.0", "main", False, "owner", False),
        ("release/test", "feature/test-alpha.1", True, "owner", False),
    ],
)
def test_release_policy(base, head, internal, author, allowed):
    repo = "example/project"
    result = subprocess.run(
        [
            sys.executable,
            str(POLICY),
            base,
            head,
            repo,
            repo if internal else "fork/project",
            author,
        ],
        check=False,
    )
    assert result.returncode == (0 if allowed else 3)


@pytest.mark.parametrize("branch", ["main", "release"])
def test_ruleset_checks_run_on_every_pr(branch):
    github = POLICY.parents[1] / ".github"
    ruleset = json.loads((github / "rulesets" / f"{branch}.json").read_text())
    target = "main" if branch == "main" else "release/*"
    assert ruleset["conditions"]["ref_name"]["include"] == [f"refs/heads/{target}"]
    assert ruleset["enforcement"] == "disabled"
    checks = next(
        rule["parameters"]["required_status_checks"]
        for rule in ruleset["rules"]
        if rule["type"] == "required_status_checks"
    )
    required = {check["context"] for check in checks}
    assert required == {"unit", "lint", "persistence", "validate-codeowners", "release-policy"}
    jobs = []
    for path in (github / "workflows").glob("*.yml"):
        workflow = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
        trigger = workflow["on"].get("pull_request")
        if trigger is None or target not in trigger.get("branches", []):
            continue
        assert not {"paths", "paths-ignore"} & trigger.keys()
        for key, job in workflow["jobs"].items():
            jobs.append(job.get("name", key))
    for check in required:
        assert jobs.count(check) == 1


@pytest.mark.parametrize(
    "enforce,head,expected",
    [
        ("", "feature/4.17.0-alpha.1", 0),
        ("false", "feature/4.17.0-alpha.1", 0),
        ("true", "feature/4.17.0-alpha.1", 3),
        ("true", "release/4.17.0", 0),
    ],
)
def test_release_policy_workflow(enforce, head, expected):
    root = POLICY.parents[1]
    workflow = yaml.safe_load((root / ".github/workflows/release-policy.yml").read_text())
    command = workflow["jobs"]["release-policy"]["steps"][-1]["run"]
    result = subprocess.run(
        ["bash", "-e", "-c", command],
        cwd=root,
        env={
            "PATH": os.environ["PATH"],
            "GITHUB_BASE_REF": "main",
            "GITHUB_HEAD_REF": head,
            "GITHUB_REPOSITORY": "example/project",
            "SOURCE_REPO": "example/project",
            "AUTHOR": "owner",
            "ENFORCE": enforce,
        },
        check=False,
    )
    assert result.returncode == expected
