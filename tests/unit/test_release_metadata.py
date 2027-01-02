import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/release_metadata.py"


@pytest.mark.parametrize(
    "tag,runtime,prerelease",
    [
        ("v4.16.0-alpha.4", "4.16.0a4", True),
        ("v4.16.0-beta.1", "4.16.0b1", True),
        ("v4.16.0-rc.12", "4.16.0rc12", True),
        ("v4.16.0", "4.16.0", False),
        ("v4.20.0", "4.20.0", False),
        ("v4.21.0-alpha.9", "4.21.0a9", True),
        ("v4.21.0-alpha.10", "4.21.0a10", True),
        ("v4.21.0-alpha.11", "4.21.0a11", True),
        ("v4.21.0-alpha.12", "4.21.0a12", True),
        ("v4.21.0-beta.1", "4.21.0b1", True),
        ("v4.21.0-beta.2", "4.21.0b2", True),
        ("v4.21.0-rc.1", "4.21.0rc1", True),
        ("v4.21.0", "4.21.0", False),
        ("v4.22.0-alpha.2", "4.22.0a2", True),
        ("v4.22.0-alpha.1", "4.22.0a1", True),
    ],
)
def test_release_version(tag, runtime, prerelease):
    output = subprocess.check_output([sys.executable, SCRIPT, tag], text=True)
    assert dict(line.split("=", 1) for line in output.splitlines()) == {
        "version": tag[1:],
        "runtime": runtime,
        "prerelease": str(prerelease).lower(),
    }


@pytest.mark.parametrize(
    "tag",
    ["4.16.0", "v4.16", "v04.16.0", "v4.16.0-beta.0", "v4.16.0-rc.01", "v4.16.0\nlatest"],
)
def test_invalid_tag(tag):
    assert subprocess.run([sys.executable, SCRIPT, tag]).returncode == 1


@pytest.mark.parametrize(
    "results,allowed",
    [
        ([{"Packages": [{}]}], True),
        ([{"Packages": [{}], "Vulnerabilities": [{"Severity": "HIGH"}]}], True),
        ([{"Packages": [{}]}, {"Vulnerabilities": [{"Severity": "CRITICAL"}]}], False),
        ([], False),
        ([{}], False),
    ],
)
def test_release_gate(tmp_path, results, allowed):
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"Results": results}))
    result = subprocess.run([sys.executable, SCRIPT, "v4.16.0-beta.1", "--report", report])
    assert result.returncode == (0 if allowed else 1)


def test_tag_must_match_image_build_version(tmp_path):
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text("ARG LOCALSTACK_BUILD_VERSION=4.16.0b1\n")
    for tag, status in [("v4.16.0-beta.1", 0), ("v4.16.0", 1), ("v4.16.0-beta.2", 1)]:
        result = subprocess.run([sys.executable, SCRIPT, tag, "--dockerfile", dockerfile])
        assert result.returncode == status


def test_release_workflow_requires_tag_approval_and_checks():
    import yaml

    workflow = yaml.load(
        (ROOT / ".github/workflows/release.yml").read_text(), Loader=yaml.BaseLoader
    )
    jobs = workflow["jobs"]
    publish = jobs["publish"]
    assert publish["environment"] == "production"
    assert "github.event_name == 'push'" in publish["if"]
    assert "github.ref_type == 'tag'" in publish["if"]
    assert "verify" in publish["needs"]
    assert set(jobs["verify"]["needs"]) == {"metadata", "ci", "helpers", "image"}
    assert "required_reviewers" in jobs["verify"]["steps"][0]["run"]
    assert workflow["permissions"] == {"contents": "read"}


def test_preview_tag_matches_docker_workflow_and_runtime():
    import yaml

    workflows = ROOT / ".github/workflows"
    release = yaml.load((workflows / "release.yml").read_text(), Loader=yaml.BaseLoader)
    docker = yaml.load((workflows / "docker-build.yml").read_text(), Loader=yaml.BaseLoader)
    tag = release["on"]["workflow_dispatch"]["inputs"]["tag"]["default"]
    image = docker["env"]["LOCALSTACK_IMAGE"]
    assert image == f"nimbora-community:{tag.removeprefix('v')}"
    subprocess.run([sys.executable, SCRIPT, tag, "--dockerfile", ROOT / "Dockerfile"], check=True)


def test_stable_preview_matches_compose_default():
    import yaml

    release = yaml.load(
        (ROOT / ".github/workflows/release.yml").read_text(), Loader=yaml.BaseLoader
    )
    tag = release["on"]["workflow_dispatch"]["inputs"]["tag"]["default"].removeprefix("v")
    if "-" in tag:
        pytest.skip("Compose tracks stable releases during prerelease development")
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    assert compose["services"]["localstack"]["image"] == (
        f"${{LOCALSTACK_IMAGE:-liddletech/nimbora-community:{tag}}}"
    )

    image = f"liddletech/nimbora-community:{tag}"
    assert f"LOCALSTACK_IMAGE={image}" in (ROOT / ".env.example").read_text().splitlines()
    for path in ("README.md", "DOCKER.md"):
        assert image in (ROOT / path).read_text(), path

    updates = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text())["updates"]
    assert {item["package-ecosystem"] for item in updates} >= {"docker", "github-actions"}
    (target,) = {item["target-branch"] for item in updates}
    assert target.startswith("release/")
    assert tuple(map(int, target.removeprefix("release/").split("."))) > tuple(
        map(int, tag.split("."))
    )


def upgrade_sources(candidate):
    return json.loads(
        subprocess.check_output(
            [sys.executable, ROOT / "scripts/upgrade_policy.py", candidate], cwd=ROOT
        )
    )


def test_prerelease_uses_stable_upgrade_source_and_matching_dependency_branch():
    import yaml

    github = ROOT / ".github"
    docker = yaml.safe_load((github / "workflows/docker-build.yml").read_text())
    candidate = docker["env"]["LOCALSTACK_IMAGE"].split(":")[-1]
    if "-" not in candidate:
        pytest.skip("Stable promotion prepares the next dependency branch")
    expected = "release/" + candidate.split("-")[0]
    updates = yaml.safe_load((github / "dependabot.yml").read_text())["updates"]
    assert {update["package-ecosystem"] for update in updates} >= {"docker", "github-actions"}
    assert all(update.get("target-branch") == expected for update in updates)

    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    image = compose["services"]["localstack"]["image"].split(":-")[1].removesuffix("}")
    assert "-" not in image.split(":")[-1]
    assert image.split(":")[-1] in upgrade_sources(candidate)


def test_candidate_documentation_matches_release():
    import yaml

    workflow = yaml.load(
        (ROOT / ".github/workflows/release.yml").read_text(), Loader=yaml.BaseLoader
    )
    tag = workflow["on"]["workflow_dispatch"]["inputs"]["tag"]["default"]
    version = tag.removeprefix("v")
    image = f"nimbora-community:{version}"
    for path in (
        "README.md",
        "docs/CONTRIBUTING.md",
        "docs/IMAGE-REPORTS.md",
        "docs/RELEASING.md",
        "docs/development-environment-setup/README.md",
    ):
        assert image in (ROOT / path).read_text(), path
    assert f"## Preview {version}\n" in (ROOT / "docs/RELEASING.md").read_text()
    first_entry = (ROOT / "CHANGELOG.md").read_text().split("\n## ", 1)[1].splitlines()[0]
    assert first_entry == version or first_entry.startswith(f"[{version}](")
    overview = (ROOT / "DOCKER.md").read_text()
    assert "liddletech/nimbora-community:latest" in overview
    assert "localstack/localstack:latest" not in overview


def test_stable_checks_previous_release_and_rc_upgrade():
    import yaml

    workflow = yaml.safe_load((ROOT / ".github/workflows/docker-build.yml").read_text())
    version = workflow["env"]["LOCALSTACK_IMAGE"].split(":")[-1]
    if "-" in version:
        pytest.skip("Upgrade sources change during prerelease development")
    seeds = upgrade_sources(version)
    if version.endswith(".0"):
        assert seeds[-1].startswith(f"{version}-rc.")
    elif len(seeds) == 3:
        assert seeds[-1].startswith(f"{version}-")


def test_parallel_image_checks_preserve_upgrade_coverage():
    import yaml

    workflow = yaml.safe_load((ROOT / ".github/workflows/docker-build.yml").read_text())
    jobs = workflow["jobs"]
    strategy = jobs["upgrade"]["strategy"]
    assert strategy["fail-fast"] is False
    assert strategy["max-parallel"] == 3
    assert strategy["matrix"]["seed"] == "${{ fromJSON(needs.build.outputs.seeds) }}"
    assert jobs["build"]["outputs"]["seeds"] == "${{ steps.version.outputs.seeds }}"
    candidate = workflow["env"]["LOCALSTACK_IMAGE"].split(":")[-1]
    seeds = upgrade_sources(candidate)
    assert 2 <= len(seeds) == len(set(seeds)) <= 3
    assert all("-" not in seed for seed in seeds[:2])
    assert jobs["upgrade"]["env"]["SEED_ENCRYPTED"] == "1"
    assert jobs["upgrade"]["env"]["SEED_IMAGE"] == "liddletech/nimbora-community:${{ matrix.seed }}"
    assert set(jobs["persistence"]["needs"]) == {"build", "recovery", "upgrade", "scan"}
    assert jobs["persistence"]["if"] == "always()"
    for name in ("recovery", "upgrade", "scan"):
        assert jobs[name]["needs"] == "build"
        loader = next(
            s for s in jobs[name]["steps"] if s.get("uses") == "./.github/actions/load-image"
        )
        assert loader["with"]["image-id"] == "${{ needs.build.outputs.image_id }}"


@pytest.mark.parametrize(
    "change,expected",
    [
        ({}, 0),
        ({"BUILD": "failure"}, 1),
        ({"RECOVERY": "cancelled"}, 1),
        ({"SCAN": "skipped"}, 1),
        ({"UPGRADE": "failure"}, 1),
        ({"UPGRADE": "skipped"}, 1),
        ({"UPGRADE": "skipped", "EXPECTED_UPGRADE": "skipped"}, 0),
        ({"UPGRADE": "failure", "EXPECTED_UPGRADE": "skipped"}, 1),
    ],
)
def test_persistence_required_check(tmp_path, change, expected):
    import yaml

    workflow = yaml.safe_load((ROOT / ".github/workflows/docker-build.yml").read_text())
    step = workflow["jobs"]["persistence"]["steps"][0]
    env = dict.fromkeys(step["env"], "success")
    env.update(change, GITHUB_STEP_SUMMARY=str(tmp_path / "summary"))
    result = subprocess.run(["bash", "-e", "-c", step["run"]], env=env)
    assert result.returncode == expected


@pytest.mark.parametrize("expected_id", ["", "sha256:different", "sha256:built"])
def test_worker_rejects_missing_or_different_image_id(tmp_path, expected_id):
    import os

    import yaml

    action = yaml.safe_load((ROOT / ".github/actions/load-image/action.yml").read_text())
    docker = tmp_path / "docker"
    docker.write_text(
        "#!/bin/bash\n"
        'case "$1" in\n'
        '  load) test "$3" = "$RUNNER_TEMP/image.tar.gz" ;;\n'
        '  image) test "$2" = inspect && test "${!#}" = "$LOCALSTACK_IMAGE" && echo sha256:built ;;\n'
        "  *) exit 1 ;;\n"
        "esac\n"
    )
    docker.chmod(0o755)
    summary = tmp_path / "summary"
    env = dict(
        os.environ,
        PATH=f"{tmp_path}:{os.environ['PATH']}",
        RUNNER_TEMP=str(tmp_path),
        LOCALSTACK_IMAGE="nimbora-community:test",
        IMAGE_ID=expected_id,
        GITHUB_STEP_SUMMARY=str(summary),
    )
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", action["runs"]["steps"][-1]["run"]], env=env
    )
    assert (result.returncode == 0) == (expected_id == "sha256:built")
    assert summary.exists() == (result.returncode == 0)


def test_ci_performance_triggers():
    import yaml

    for name in ("ci", "docker-build"):
        workflow = yaml.load(
            (ROOT / f".github/workflows/{name}.yml").read_text(), Loader=yaml.BaseLoader
        )
        assert set(workflow["on"]["pull_request"]["types"]) == {
            "opened",
            "synchronize",
            "reopened",
            "ready_for_review",
        }
        assert (
            workflow["concurrency"]["cancel-in-progress"]
            == "${{ github.event_name == 'pull_request' }}"
        )
        if name == "docker-build":
            gate = workflow["jobs"]["persistence"]
            assert gate["permissions"]["actions"] == "read"
            timing = gate["steps"][-1]
            assert timing["continue-on-error"] == "true"
            assert timing["if"] == "always()"
            assert "workflow_timings.py" in timing["run"]


def test_workflow_timings():
    def job(name, start, finish):
        return {
            "name": name,
            "started_at": f"2026-12-29T12:{start}:00Z",
            "completed_at": f"2026-12-29T12:{finish}:00Z",
            "conclusion": "success",
        }

    jobs = [
        job("image / build", "00", "02"),
        job("image / upgrade (old)", "02", "06"),
        job("image / upgrade (new)", "03", "08"),
        job("ci / unit", "00", "05"),
        {"name": "image / persistence", "conclusion": None},
        {"name": "publish", "conclusion": "skipped"},
    ]
    for rows, matrix in [(jobs, "6m 00s"), ([job("build", "00", "02")], "No upgrade jobs")]:
        report = subprocess.check_output(
            [sys.executable, ROOT / "scripts/workflow_timings.py"],
            input=json.dumps({"jobs": rows}),
            text=True,
        )
        assert matrix in report
        if rows == jobs:
            assert "16m 00s" in report
            assert "8m 00s" in report
            assert "upgrade (new)" in report


@pytest.mark.parametrize(
    "failure",
    [
        "",
        "runtime_dependencies",
        "persistence_disabled",
        "dynamodbstreams_persistence",
        "persistence",
    ],
)
def test_recovery_checks_overlap_and_propagate_failures(tmp_path, failure):
    import yaml

    workflow = yaml.safe_load((ROOT / ".github/workflows/docker-build.yml").read_text())
    assert any(
        step.get("run") == "bash scripts/test_recovery.sh"
        for step in workflow["jobs"]["recovery"]["steps"]
    )
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    checks = [
        "runtime_dependencies",
        "persistence_disabled",
        "dynamodbstreams_persistence",
        "persistence",
    ]
    for check in checks:
        # Each side must start before the other can finish.
        peer = "runtime_dependencies" if check == "persistence" else "persistence"
        (scripts / f"test_{check}.sh").write_text(
            f"touch {check}\n"
            f"for i in {{1..100}}; do if test -f {peer}; then break; fi; sleep 0.02; done\n"
            f"test -f {peer} || exit 2\n"
            f"exit {int(check == failure)}\n"
        )
    result = subprocess.run(["bash", ROOT / "scripts/test_recovery.sh"], cwd=tmp_path, timeout=10)
    assert result.returncode == int(bool(failure))
    assert all((tmp_path / check).exists() for check in checks)
