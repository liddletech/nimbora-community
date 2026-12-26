import runpy
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
DIGEST = "sha256:" + "a" * 64


@pytest.fixture
def overview(monkeypatch):
    publish = runpy.run_path(str(ROOT / "scripts/publish_overview.py"))["publish"]
    hub = Mock()
    monkeypatch.setitem(publish.__globals__, "hub", hub)
    monkeypatch.setitem(publish.__globals__, "sleep", lambda _: None)
    monkeypatch.setenv("DOCKERHUB_USERNAME", "test")
    monkeypatch.setenv("DOCKERHUB_OVERVIEW_TOKEN", "dummy")
    return publish, hub


def test_overview_only_after_verified_stable_release():
    workflow = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())
    job = workflow["jobs"]["overview"]
    assert "publish" in job["needs"]
    assert "needs.publish.outputs.stable_digest != ''" in job["if"]
    assert job["environment"] == "production"
    assert job["concurrency"] == workflow["jobs"]["publish"]["concurrency"]


def test_overview_unchanged_skips_login(overview):
    publish, hub = overview
    hub.side_effect = [{"digest": DIGEST}, {"digest": DIGEST}, {"full_description": "current"}]
    publish("v4.19.0", DIGEST, "current")
    assert hub.call_count == 3


@pytest.mark.parametrize("tag", ["v4.19.0-alpha.1", "v4.19.0-rc.1", "main"])
def test_overview_rejects_nonstable_tags(overview, tag):
    publish, hub = overview
    with pytest.raises(ValueError):
        publish(tag, DIGEST, "candidate")
    hub.assert_not_called()


def test_overview_rejects_stale_digest(overview):
    publish, hub = overview
    hub.side_effect = [{"digest": DIGEST}, {"digest": "stale"}]
    with pytest.raises(RuntimeError, match="digest"):
        publish("v4.19.0", DIGEST, "old")
    assert hub.call_count == 2


@pytest.mark.parametrize("visible", [True, False])
def test_overview_verifies_public_readback(overview, visible):
    publish, hub = overview
    old = {"full_description": "old"}
    hub.side_effect = [
        {"digest": DIGEST},
        {"digest": DIGEST},
        old,
        {"access_token": "example"},
        {},
        old,
        {"full_description": "new"} if visible else old,
        old,
    ]
    if visible:
        publish("v4.19.0", DIGEST, "new")
    else:
        with pytest.raises(RuntimeError, match="readback"):
            publish("v4.19.0", DIGEST, "new")
    assert hub.call_args_list[3].args == (
        "POST",
        "/v2/auth/token",
        {"identifier": "test", "secret": "dummy"},
    )
    patches = [c for c in hub.call_args_list if c.args[0] == "PATCH"]
    assert len(patches) == 1
    assert patches[0].args[1:] == (
        "/v2/repositories/liddletech/nimbora-community/",
        {"full_description": "new"},
        "example",
    )


def test_retry_after_lost_patch_response_only_reads_public_state(overview):
    publish, hub = overview
    tags = [{"digest": DIGEST}, {"digest": DIGEST}]
    hub.side_effect = [
        *tags,
        {"full_description": "previous"},
        {"access_token": "example"},
        TimeoutError(),
        *tags,
        {"full_description": "current"},
    ]
    with pytest.raises(TimeoutError):
        publish("v4.19.0", DIGEST, "current")
    publish("v4.19.0", DIGEST, "current")
    assert sum(call.args[0] == "PATCH" for call in hub.call_args_list) == 1


def test_docker_tokens_are_separate():
    jobs = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())["jobs"]
    for name, key in (("overview", "DOCKERHUB_OVERVIEW_TOKEN"), ("publish", "DOCKERHUB_TOKEN")):
        bindings = [step["env"][key] for step in jobs[name]["steps"] if key in step.get("env", {})]
        assert bindings == ["${{ secrets." + key + " }}"]

    assert "secrets.DOCKERHUB_TOKEN" not in str(jobs["overview"])
    assert "secrets.DOCKERHUB_OVERVIEW_TOKEN" not in str(jobs["publish"])


def test_missing_overview_token_never_uses_image_token(overview, monkeypatch):
    publish, hub = overview
    monkeypatch.setenv("DOCKERHUB_TOKEN", "image-only")
    monkeypatch.setenv("DOCKERHUB_OVERVIEW_TOKEN", "")
    hub.side_effect = [{"digest": DIGEST}, {"digest": DIGEST}, {"full_description": "old"}]
    with pytest.raises(RuntimeError, match="DOCKERHUB_OVERVIEW_TOKEN"):
        publish("v4.19.0", DIGEST, "new")
    assert hub.call_count == 3
