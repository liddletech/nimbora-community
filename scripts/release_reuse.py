"""Verify and pin trusted branch artifacts for an exact release commit."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from release_metadata import TAG
from upgrade_policy import sources

REPO = "liddletech/nimbora-community"
MAX_AGE = 24 * 3600
REPORTS = {"summary.md", "packages.json", "trivy.sarif", "sbom.cdx.json", "candidate.json"}


def require(condition, message: str) -> None:
    if not condition:
        raise ValueError(message)


def source_branch(tag: str) -> str:
    version = TAG.fullmatch(tag)
    require(version, "Invalid candidate tag")
    return f"release/{version['base']}" if version["phase"] else "main"


def api(path: str) -> dict:
    return json.loads(
        subprocess.check_output(["gh", "api", f"repos/{REPO}/actions/{path}"], timeout=25)
    )


def validate_run(run: dict, workflow: str, sha: str, branch: str, now: float) -> None:
    created = datetime.fromisoformat(run["created_at"].replace("Z", "+00:00")).timestamp()
    require(
        run["head_repository"]["full_name"] == REPO
        and run["path"] == f".github/workflows/{workflow}"
        and run["event"] == "push"
        and run["head_sha"] == sha
        and run["head_branch"] == branch
        and run["status"] == "completed"
        and run["conclusion"] == "success"
        and 0 <= now - created < MAX_AGE,
        f"No recent successful {workflow} push at this commit",
    )
    # A partial image rerun can mix artifacts from different attempts.
    if workflow == "docker-build.yml":
        require(run["run_attempt"] == 1, "Image run was retried")


def trusted_run(workflow: str, sha: str, branch: str, jobs: set[str]) -> int:
    result = api(f"workflows/{workflow}/runs?event=push&branch={branch}&head_sha={sha}&per_page=1")
    run = result["workflow_runs"][0]
    validate_run(run, workflow, sha, branch, time.time())
    run_id = run["id"]
    completed = api(f"runs/{run_id}/jobs?per_page=100")["jobs"]
    passed = {job["name"] for job in completed if job["conclusion"] == "success"}
    require(jobs <= passed, f"Missing successful jobs in {workflow}")
    return run_id


def evidence(tag: str, sha: str) -> dict:
    branch = source_branch(tag)
    ci = trusted_run("ci.yml", sha, branch, {"lint", "unit"})
    seeds = sources(tag[1:], Path("CHANGELOG.md").read_text())
    jobs = {"build", "recovery", "scan", "persistence", *(f"upgrade ({seed})" for seed in seeds)}
    run = trusted_run("docker-build.yml", sha, branch, jobs)
    artifacts = api(f"runs/{run}/artifacts?per_page=100")["artifacts"]
    result = {"ci": ci, "run": run, "sha": sha, "tag": tag}
    for name in ("release-image", "image-reports"):
        matches = [a for a in artifacts if a["name"] == name]
        require(len(matches) == 1, f"Missing or ambiguous {name}")
        item = matches[0]
        expiry = datetime.fromisoformat(item["expires_at"].replace("Z", "+00:00")).timestamp()
        require(not item["expired"] and expiry > time.time(), f"Expired {name}")
        require(re.fullmatch(r"sha256:[a-f0-9]{64}", item["digest"]), "Missing artifact digest")
        result[name] = {"id": item["id"], "digest": item["digest"]}
    return result


def unpack(path: Path, digest: str, target: Path, names: set[str]) -> None:
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            checksum.update(chunk)
    require("sha256:" + checksum.hexdigest() == digest, "Artifact digest mismatch")
    with zipfile.ZipFile(path) as archive:
        require(sorted(archive.namelist()) == sorted(names), "Unexpected artifact contents")
        target.mkdir(exist_ok=True)
        for name in names:
            require(archive.getinfo(name).file_size > 0, "Empty artifact file")
            with archive.open(name) as src, (target / name).open("wb") as dst:
                shutil.copyfileobj(src, dst)


def check_reports(folder: Path, tag: str, sha: str) -> str:
    candidate = json.loads((folder / "candidate.json").read_text())
    image = candidate["image"]
    require(candidate["tag"] == tag and candidate["sha"] == sha, "Wrong candidate")
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", image), "Invalid image ID")
    summary = (folder / "summary.md").read_text()
    require(f"Image ID `{image}`" in summary and "| CRITICAL | 0 |" in summary, "Scan gate failed")
    packages = json.loads((folder / "packages.json").read_text())
    require(isinstance(packages, list) and packages, "Missing inventory")
    require(json.loads((folder / "sbom.cdx.json").read_text())["components"], "Empty SBOM")
    require(json.loads((folder / "trivy.sarif").read_text())["runs"], "Empty SARIF")
    return image


def fetch(proof: dict, root: Path) -> str:
    for key, target, names in [
        ("image-reports", root / "reports", REPORTS),
        ("release-image", root, {"image.tar.gz"}),
    ]:
        artifact = proof[key]
        path = root / "download.zip"
        with path.open("wb") as stream:
            subprocess.run(
                ["gh", "api", f"repos/{REPO}/actions/artifacts/{artifact['id']}/zip"],
                stdout=stream,
                check=True,
                timeout=180,
            )
        unpack(path, artifact["digest"], target, names)
        path.unlink()
        if key == "image-reports":
            image = check_reports(target, proof["tag"], proof["sha"])
    return image


def main() -> None:
    tag, sha = os.environ["TAG"], os.environ["GITHUB_SHA"]
    require(os.environ["GITHUB_REPOSITORY"] == REPO, "Unexpected repository")
    proof = evidence(tag, sha)
    pinned = os.environ.get("PINNED")
    if pinned:
        require(proof == json.loads(pinned), "Verification evidence changed after approval")
    with TemporaryDirectory(dir=os.environ["RUNNER_TEMP"]) as tmp:
        root = Path(tmp)
        image = fetch(proof, root)
        archive = root / "image.tar.gz"
        if pinned:
            require(image == os.environ["IMAGE_ID"], "Image changed after approval")
            shutil.move(root / "reports", "reports")
            archive.replace(root.parent / archive.name)
            return
        subprocess.run(["docker", "load", "--input", str(archive)], check=True)
        actual = subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Id}}", f"nimbora-community:{tag[1:]}"],
            text=True,
        ).strip()
        require(actual == image, "Image ID differs from scan")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(
            f"Reusing verified push runs {proof['ci']} and {proof['run']} for {tag} at {sha}.",
            file=summary,
        )
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print(f"image_id={image}", file=output)
        print(f"proof={json.dumps(proof, separators=(',', ':'))}", file=output)


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        zipfile.BadZipFile,
    ) as exc:
        sys.exit(f"Could not verify release artifacts: {exc}")
