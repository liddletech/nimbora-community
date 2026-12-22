"""Synchronize a verified stable release's DOCKER.md with its public Docker Hub page."""

import json
import os
import re
import subprocess
from http.client import HTTPSConnection
from time import sleep

REPOSITORY = "liddletech/nimbora-community"
ROOT = f"/v2/repositories/{REPOSITORY}/"


def hub(method: str, path: str, data: dict | None = None, token: str | None = None) -> dict:
    headers = {"Content-Type": "application/json", "Cache-Control": "no-cache"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    connection = HTTPSConnection("hub.docker.com", timeout=30)
    try:
        connection.request(method, path, json.dumps(data) if data else None, headers)
        response = connection.getresponse()
        if not 200 <= response.status < 300:
            raise RuntimeError(f"Docker Hub {method} {path} returned HTTP {response.status}")
        return json.loads(response.read() or b"{}")
    finally:
        connection.close()


def publish(tag: str, digest: str, overview: str) -> None:
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag) or not overview.strip():
        raise ValueError("Expected a stable tag and nonempty DOCKER.md")
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise ValueError("Missing verified stable digest")
    for alias in (tag[1:], "latest"):
        if hub("GET", ROOT + "tags/" + alias)["digest"] != digest:
            raise RuntimeError(f"Docker Hub {alias} digest differs from the verified release")
    if hub("GET", ROOT)["full_description"] == overview:
        print("Docker Hub overview already current")
        return
    secret = os.environ.get("DOCKERHUB_OVERVIEW_TOKEN")
    if not secret:
        raise RuntimeError("Configure DOCKERHUB_OVERVIEW_TOKEN in the production environment")
    credentials = {
        "identifier": os.environ["DOCKERHUB_USERNAME"],
        "secret": secret,
    }
    token = hub("POST", "/v2/auth/token", credentials)["access_token"]
    hub("PATCH", ROOT, {"full_description": overview}, token)
    for delay in (0, 2, 5):
        sleep(delay)
        if hub("GET", ROOT)["full_description"] == overview:
            print(f"Verified public Docker Hub overview for {tag}")
            return
    raise RuntimeError("Docker Hub overview readback differs from DOCKER.md")


if __name__ == "__main__":
    sha = os.environ["GITHUB_SHA"]
    if subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() != sha:
        raise RuntimeError("Checkout differs from the release commit")
    content = subprocess.check_output(["git", "show", "HEAD:DOCKER.md"]).decode("utf-8")
    publish(os.environ["GITHUB_REF_NAME"], os.environ["STABLE_DIGEST"], content)
