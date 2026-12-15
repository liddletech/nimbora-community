#!/usr/bin/env bash
# Install the reviewed Linux x86-64 scanner in a caller-selected directory.
set -euo pipefail
dest=${1:?Specify a destination directory}
[[ $(uname -sm) == 'Linux x86_64' ]] || { echo 'Expected Linux x86_64' >&2; exit 1; }
version=0.77.0
sha256=c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6
archive=$(mktemp)
trap 'rm -f "$archive"' EXIT
curl -fsSL --retry 3 --max-time 180 -o "$archive" \
  "https://github.com/aquasecurity/trivy/releases/download/v$version/trivy_${version}_Linux-64bit.tar.gz"
echo "$sha256  $archive" | sha256sum --check -
mkdir -p "$dest"
tar -xzf "$archive" -C "$dest" trivy
"$dest/trivy" --version
