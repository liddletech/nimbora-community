#!/usr/bin/env bash
# Invoked only by the approved production job on a tag push.
set -euo pipefail
[[ $GITHUB_EVENT_NAME == push && $GITHUB_REF_TYPE == tag ]]
[[ $GH_REPO == liddletech/nimbora-community ]]
tag=$GITHUB_REF_NAME
version=${tag#v}
repo=liddletech/nimbora-community
target=$repo:$version
metadata=$(python3 scripts/release_metadata.py "$tag" --dockerfile Dockerfile)
grep -Fxq "prerelease=$PRERELEASE" <<< "$metadata"
[[ $(gh api "repos/$GH_REPO/commits/$tag" --jq .sha) == "$GITHUB_SHA" ]]
[[ $(git rev-parse HEAD) == "$GITHUB_SHA" ]]
: "${DOCKERHUB_USERNAME:?Configure production Docker Hub username}"
: "${DOCKERHUB_TOKEN:?Configure production Docker Hub access token}"

assets=(reports/{sbom.cdx.json,packages.json,trivy.sarif,summary.md})
for asset in "${assets[@]}"; do test -s "$asset"; done
grep -Fq "$IMAGE_ID" reports/summary.md
docker load --input "$RUNNER_TEMP/image.tar.gz"
[[ $(docker image inspect --format '{{.Id}}' "nimbora-community:$version") == "$IMAGE_ID" ]]

# A patch for an older release line must never move the stable aliases backwards.
flags=(--latest=false)
if [[ $PRERELEASE == true ]]; then
  flags+=(--prerelease)
else
  newest=$(git tag --list | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1)
  if [[ "$newest" == "$tag" && $(gh api "repos/$GH_REPO/commits/main" --jq .sha) == "$GITHUB_SHA" ]]; then
    flags=(--latest=true)
  fi
fi

printf '%s' "$DOCKERHUB_TOKEN" | docker login -u "$DOCKERHUB_USERNAME" --password-stdin
trap 'docker logout >/dev/null' EXIT
# Permit recovery after an interrupted release only for an identical image.
if docker pull "$target" > "$RUNNER_TEMP/pull.log" 2>&1; then
  [[ $(docker image inspect --format '{{.Id}}' "$target") == "$IMAGE_ID" ]] ||
    { echo "Refusing to overwrite $target"; exit 1; }
elif grep -Eiq 'manifest unknown|manifest for .* not found|: not found$' "$RUNNER_TEMP/pull.log"; then
  docker tag "$IMAGE_ID" "$target"
  docker push "$target"
  docker pull "$target"
  [[ $(docker image inspect --format '{{.Id}}' "$target") == "$IMAGE_ID" ]]
else
  cat "$RUNNER_TEMP/pull.log" >&2
  exit 1
fi
# The loaded image can also have a digest under its local build name.
digest=$(docker image inspect --format '{{json .RepoDigests}}' "$target" |
  jq -er --arg repo "$repo" '
    map(ltrimstr("docker.io/") | select(startswith($repo + "@sha256:") and test("@sha256:[0-9a-f]{64}$")))
    | unique
    | if length == 1 then .[0] else error("Expected one digest for " + $repo) end')
gh release create "$tag" --verify-tag --generate-notes --title "Nimbora-Community $version" \
  --notes "Docker image \`$target\` (\`$digest\`)" "${flags[@]}" "${assets[@]}"
if [[ ${flags[0]} == --latest=true ]]; then
  docker tag "$IMAGE_ID" "$repo:latest"
  docker push "$repo:latest"
  docker pull "$repo:latest"
  if [[ $(docker image inspect --format '{{.Id}}' "$repo:latest") != "$IMAGE_ID" ]]; then
    echo "::error::$repo:latest does not match the verified image for $target"
    exit 1
  fi
  echo "Verified $repo:latest matches $target ($IMAGE_ID)"
  echo "stable_digest=${digest#*@}" >> "$GITHUB_OUTPUT"
fi
