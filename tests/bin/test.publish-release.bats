#!/usr/bin/env bats

setup() {
  cd "$BATS_TEST_TMPDIR"
  mkdir scripts reports
  cp "$BATS_TEST_DIRNAME"/../../scripts/{release_metadata.py,publish_release.sh} scripts/
  export GITHUB_EVENT_NAME=push GITHUB_REF_TYPE=tag GH_REPO=liddletech/nimbora-community
  export digest="liddletech/nimbora-community@sha256:$(printf '%064d' 1)"
  export GITHUB_SHA=commit IMAGE_ID=sha256:tested RUNNER_TEMP="$PWD"
  export GITHUB_OUTPUT="$PWD/outputs"
  export DOCKERHUB_USERNAME=example DOCKERHUB_TOKEN=placeholder
  export GITHUB_REF_NAME=v4.16.0-beta.1 PRERELEASE=true
  echo 'ARG LOCALSTACK_BUILD_VERSION=4.16.0b1' > Dockerfile
  for file in reports/{summary.md,packages.json,sbom.cdx.json,trivy.sarif}; do
    echo "$IMAGE_ID" > "$file"
  done

  function gh() {
    case "$1" in
      api) echo "${remote_sha:-commit}" ;;
      release) echo "release $*" >> calls ;;
      *) return 1 ;;
    esac
  }

  function git() {
    case "$1" in
      rev-parse) echo commit ;;
      tag) printf '%s\n' v4.15.0 "$GITHUB_REF_NAME" "${newer:-}" ;;
      *) return 1 ;;
    esac
  }

  function docker() {
    echo "docker $*" >> calls
    case "$1" in
      login) cat >/dev/null ;;
      image)
        if [[ "$*" == *:latest && -n ${stale_latest:-} ]]; then echo sha256:old; return; fi
        if [[ "$*" == *RepoDigests* ]]; then
          if [[ "$*" == *"json .RepoDigests"* ]]; then
            printf '["nimbora-community@sha256:local","%s"]\n' "$digest"
          else
            echo nimbora-community@sha256:local
          fi
        else
          echo "${loaded:-sha256:tested}"
        fi ;;
      pull)
        if [[ ! -f pushed ]]; then echo 'manifest unknown' >&2; return 1; fi ;;
      push) touch pushed ;;
      tag|load|logout) ;;
      *) return 1 ;;
    esac
  }
  export -f docker gh git
}

stable() {
  export GITHUB_REF_NAME=v4.16.0 PRERELEASE=false
  echo 'ARG LOCALSTACK_BUILD_VERSION=4.16.0' > Dockerfile
}

@test "beta publishes versioned image and attaches reports without moving latest" {
  run bash scripts/publish_release.sh
  [ "$status" -eq 0 ]
  grep -q 'docker push liddletech/nimbora-community:4.16.0-beta.1' calls
  grep -q 'release create v4.16.0-beta.1 .*--latest=false --prerelease .*sbom.cdx.json .*trivy.sarif' calls
  ! grep -q ':latest' calls
  [ ! -s "$GITHUB_OUTPUT" ]
}

@test "newest stable release advances both stable aliases" {
  stable
  run bash scripts/publish_release.sh
  [ "$status" -eq 0 ]
  grep -q -- '--latest=true' calls
  grep -q 'docker push liddletech/nimbora-community:latest' calls
  grep -Fxq "stable_digest=${digest#*@}" "$GITHUB_OUTPUT"
}

@test "older stable release cannot move latest backwards" {
  stable
  export newer=v4.20.0
  run bash scripts/publish_release.sh
  [ "$status" -eq 0 ]
  grep -q -- '--latest=false' calls
  ! grep -q ':latest' calls
  [ ! -s "$GITHUB_OUTPUT" ]
}

@test "manual dispatch cannot publish" {
  export GITHUB_EVENT_NAME=workflow_dispatch
  run bash scripts/publish_release.sh
  [ "$status" -ne 0 ]
  [ ! -e calls ]
}

@test "moved tag fails before login" {
  export remote_sha=other
  run bash scripts/publish_release.sh
  [ "$status" -ne 0 ]
  [ ! -e calls ]
}

@test "unexpected image fails before login" {
  export loaded=sha256:other
  run bash scripts/publish_release.sh
  [ "$status" -ne 0 ]
  ! grep -q 'docker login' calls
}

@test "RC release uses the Docker Hub digest and leaves latest unchanged" {
  export GITHUB_REF_NAME=v4.16.0-rc.1
  echo 'ARG LOCALSTACK_BUILD_VERSION=4.16.0rc1' > Dockerfile
  run bash scripts/publish_release.sh
  [ "$status" -eq 0 ]
  grep -Fq "docker push liddletech/nimbora-community:4.16.0-rc.1" calls
  grep -Fq "$digest" calls
  grep -q -- '--latest=false --prerelease' calls
  ! grep -q ':latest' calls
  [ ! -s "$GITHUB_OUTPUT" ]
}

@test "missing Docker Hub digest blocks GitHub release creation" {
  export digest="another/repository@sha256:$(printf '%064d' 2)"
  run bash scripts/publish_release.sh
  [ "$status" -ne 0 ]
  ! grep -q 'release create' calls
}

@test "stable publication fails if latest pulls an older image" {
  stable
  export stale_latest=1
  run bash scripts/publish_release.sh
  [ "$status" -ne 0 ]
  grep -q 'docker pull liddletech/nimbora-community:latest' calls
  [[ "$output" == *"latest does not match"* ]]
  [ ! -s "$GITHUB_OUTPUT" ]
}
