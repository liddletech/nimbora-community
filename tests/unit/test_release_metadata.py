import json
import re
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
    image = docker["jobs"]["persistence"]["env"]["LOCALSTACK_IMAGE"]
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


def test_prerelease_uses_stable_upgrade_source_and_matching_dependency_branch():
    import yaml

    github = ROOT / ".github"
    docker = yaml.safe_load((github / "workflows/docker-build.yml").read_text())
    job = docker["jobs"]["persistence"]
    candidate = job["env"]["LOCALSTACK_IMAGE"].split(":")[-1]
    if "-" not in candidate:
        pytest.skip("Stable promotion prepares the next dependency branch")
    expected = "release/" + candidate.split("-")[0]
    updates = yaml.safe_load((github / "dependabot.yml").read_text())["updates"]
    assert {update["package-ecosystem"] for update in updates} >= {"docker", "github-actions"}
    assert all(update.get("target-branch") == expected for update in updates)

    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    image = compose["services"]["localstack"]["image"].split(":-")[1].removesuffix("}")
    assert "-" not in image.split(":")[-1]
    assert any(step.get("env", {}).get("SEED_IMAGE") == image for step in job["steps"])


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
    job = workflow["jobs"]["persistence"]
    version = job["env"]["LOCALSTACK_IMAGE"].split(":")[-1]
    if "-" in version:
        pytest.skip("Upgrade sources change during prerelease development")
    releases = re.findall(
        r"^## \[?(\d+\.\d+\.\d+(?:-rc\.\d+)?)(?:\]|$)",
        (ROOT / "CHANGELOG.md").read_text(),
        re.MULTILINE,
    )
    previous = next(v for v in releases if "-" not in v and v != version)
    candidate = next((v for v in releases if v.startswith(f"{version}-rc.")), None)
    seeds = {
        step["env"]["SEED_IMAGE"]
        for step in job["steps"]
        if step.get("env", {}).get("SEED_ENCRYPTED") == "1"
        and "bash scripts/test_persistence.sh" in step["run"]
    }
    assert f"liddletech/nimbora-community:{previous}" in seeds
    if candidate:
        assert f"liddletech/nimbora-community:{candidate}" in seeds
