import hashlib
import io
import runpy
import zipfile
from datetime import UTC
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SHA = "a" * 40
TAG = "v4.21.0-alpha.8"
IMAGE = "sha256:" + "b" * 64
BRANCH = "release/4.21.0"


@pytest.fixture
def reuse(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return runpy.run_path(str(ROOT / "scripts/release_reuse.py"))


@pytest.fixture
def run():
    return {
        "id": 42,
        "head_repository": {"full_name": "liddletech/nimbora-community"},
        "path": ".github/workflows/docker-build.yml",
        "head_sha": SHA,
        "head_branch": BRANCH,
        "status": "completed",
        "conclusion": "success",
        "event": "push",
        "created_at": "2026-12-29T00:00:00Z",
        "run_attempt": 1,
    }


@pytest.mark.parametrize(
    "change",
    [
        {"head_sha": "x"},
        {"event": "pull_request"},
        {"head_repository": {"full_name": "other/fork"}},
        {"head_branch": "main"},
        {"path": ".github/workflows/ci.yml"},
        {"conclusion": "failure"},
        {"status": "in_progress"},
        {"created_at": "2026-12-27T00:00:00Z"},
        {"run_attempt": 2},
    ],
)
def test_trusted_run(reuse, run, change):
    args = ("docker-build.yml", SHA, BRANCH, 1798540800 + 30)
    reuse["validate_run"](run, *args)
    with pytest.raises(ValueError):
        reuse["validate_run"](run | change, *args)


def test_source_branches(reuse):
    assert reuse["source_branch"](TAG) == BRANCH
    assert reuse["source_branch"]("v4.21.0") == "main"


def test_artifact_digest(reuse, tmp_path):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("image.tar.gz", b"test")
    digest = "sha256:" + hashlib.sha256(data.getvalue()).hexdigest()
    path = tmp_path / "artifact.zip"
    path.write_bytes(data.getvalue())
    reuse["unpack"](path, digest, tmp_path, {"image.tar.gz"})
    assert (tmp_path / "image.tar.gz").read_bytes() == b"test"
    with pytest.raises(ValueError):
        reuse["unpack"](path, IMAGE, tmp_path, {"image.tar.gz"})
    with pytest.raises(ValueError):
        reuse["unpack"](path, digest, tmp_path, {"other"})


def test_workflow_safety():
    jobs = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())["jobs"]
    for name in ["ci", "image"]:
        assert "needs.metadata.outputs.reuse" in jobs[name]["if"]
    assert jobs["verify"]["if"].startswith("always()")
    assert jobs["publish"]["environment"] == "production"
    assert "needs.verify.result == 'success'" in jobs["publish"]["if"]
    for path in (ROOT / ".github/workflows").glob("*.yml"):
        for job in yaml.safe_load(path.read_text())["jobs"].values():
            for step in job.get("steps", []):
                if step.get("uses", "").startswith("actions/checkout@"):
                    assert step["timeout-minutes"] == 5


@pytest.mark.parametrize(
    "problem", ["none", "tag", "sha", "critical", "inventory", "sbom", "sarif"]
)
def test_report_binding(reuse, tmp_path, problem):
    import json

    reports = {
        "candidate.json": {"sha": SHA, "tag": TAG, "image": IMAGE},
        "packages.json": [] if problem == "inventory" else [{"name": "foo"}],
        "sbom.cdx.json": {"components": [] if problem == "sbom" else [{}]},
        "trivy.sarif": {"runs": [] if problem == "sarif" else [{}]},
    }
    if problem in ("sha", "tag"):
        reports["candidate.json"][problem] = "other"
    for name, content in reports.items():
        (tmp_path / name).write_text(json.dumps(content))
    count = int(problem == "critical")
    (tmp_path / "summary.md").write_text(f"Image ID `{IMAGE}`\n| CRITICAL | {count} | 0 |")
    if problem == "none":
        assert reuse["check_reports"](tmp_path, TAG, SHA) == IMAGE
    else:
        with pytest.raises(ValueError):
            reuse["check_reports"](tmp_path, TAG, SHA)


@pytest.mark.parametrize(
    "problem", ["none", "expired", "missing", "duplicate", "digest", "upgrade"]
)
def test_source_evidence(reuse, run, monkeypatch, problem):
    from datetime import datetime

    created = datetime.now(UTC)
    run["created_at"] = created.isoformat()
    ci = run | {"id": 43, "path": ".github/workflows/ci.yml"}
    artifacts = [
        {
            "id": i,
            "name": name,
            "digest": IMAGE,
            "expired": False,
            "expires_at": "2099-01-01T00:00:00Z",
        }
        for i, name in enumerate(["release-image", "image-reports"], 1)
    ]
    if problem == "missing":
        artifacts.pop()
    if problem == "expired":
        artifacts[0]["expires_at"] = "2000-01-01T00:00:00Z"
    if problem == "duplicate":
        artifacts.append(artifacts[0])
    if problem == "digest":
        artifacts[0]["digest"] = "bad"

    def api(path):
        if path.startswith("workflows/"):
            return {"workflow_runs": [ci if "/ci.yml/" in path else run]}
        if "/jobs?" in path:
            names = (
                ["unit", "lint"]
                if path.startswith("runs/43/")
                else ["build", "recovery", "scan", "persistence"]
            )
            if problem != "upgrade":
                names.append("upgrade (4.20.0)")
            return {"jobs": [{"name": name, "conclusion": "success"} for name in names]}
        assert path.startswith("runs/42/artifacts?")
        return {"artifacts": artifacts}

    scope = reuse["evidence"].__globals__
    monkeypatch.setitem(scope, "api", api)
    monkeypatch.setitem(scope, "sources", lambda *_: ["4.20.0"])
    monkeypatch.chdir(ROOT)
    if problem == "none":
        proof = reuse["evidence"](TAG, SHA)
        assert proof["ci"] == 43 and proof["run"] == 42
        assert proof["release-image"] == {"id": 1, "digest": IMAGE}
    else:
        with pytest.raises(ValueError):
            reuse["evidence"](TAG, SHA)


def test_approval_rejects_replaced_artifact(reuse, monkeypatch):
    scope = reuse["main"].__globals__
    monkeypatch.setenv("GITHUB_REPOSITORY", reuse["REPO"])
    monkeypatch.setenv("TAG", TAG)
    monkeypatch.setenv("GITHUB_SHA", SHA)
    monkeypatch.setenv("PINNED", '{"run":42,"release-image":{"id":1}}')
    monkeypatch.setitem(scope, "evidence", lambda *_: {"run": 42, "release-image": {"id": 2}})
    with pytest.raises(ValueError, match="evidence changed"):
        reuse["main"]()


@pytest.mark.parametrize("matches", [False, True])
def test_lookup_only_pins_the_scanned_image(reuse, monkeypatch, tmp_path, matches):
    import json
    from unittest.mock import Mock

    scope = reuse["main"].__globals__
    output = tmp_path / "output"
    for key, value in {
        "GITHUB_REPOSITORY": reuse["REPO"],
        "TAG": TAG,
        "GITHUB_SHA": SHA,
        "RUNNER_TEMP": str(tmp_path),
        "GITHUB_OUTPUT": str(output),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("PINNED", raising=False)
    monkeypatch.chdir(tmp_path)
    proof = {"ci": 43, "run": 42, "release-image": {"id": 1}}

    def fetch(evidence, root):
        assert proof == evidence
        (root / "image.tar.gz").write_bytes(b"archive")
        (root / "reports").mkdir()
        return IMAGE

    docker = Mock()
    docker.check_output.return_value = IMAGE if matches else "sha256:" + "c" * 64
    monkeypatch.setitem(scope, "subprocess", docker)
    monkeypatch.setitem(scope, "evidence", lambda *_: proof)
    monkeypatch.setitem(scope, "fetch", fetch)
    if not matches:
        with pytest.raises(ValueError, match="differs from scan"):
            reuse["main"]()
        assert not output.exists()
        return
    reuse["main"]()
    values = dict(line.split("=", 1) for line in output.read_text().splitlines())
    assert json.loads(values["proof"]) == proof and values["image_id"] == IMAGE
    monkeypatch.setenv("PINNED", values["proof"])
    monkeypatch.setenv("IMAGE_ID", IMAGE)
    reuse["main"]()
    assert (tmp_path / "image.tar.gz").read_bytes() == b"archive"
    assert (tmp_path / "reports").is_dir()
