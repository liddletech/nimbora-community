#!/usr/bin/env bash
# Re-scan the immutable 4.21.0 image, independently of the candidate build.
set -euo pipefail
cd "$(dirname "$0")/.."
out=target/security-4210-published
digest=sha256:91f13ec3bc81882c9183076d5bf2ed0b144892bcf93697872348ace3a2b7526d
image="liddletech/nimbora-community@$digest"
mkdir -p "$out"
curl -fsSL --retry 3 --max-time 120 \
    https://github.com/liddletech/nimbora-community/releases/download/v4.21.0/trivy.sarif \
    -o "$out/published.sarif"
docker pull --platform linux/amd64 "$image"
docker image inspect --format '{{.Os}}/{{.Architecture}} {{.Id}}' "$image" | grep '^linux/amd64 sha256:' > "$out/image.txt"
echo "$image" >> "$out/image.txt"
LOCALSTACK_IMAGE="$image" bash scripts/scan_image.sh "$out"
trivy version --format json > "$out/scanner.json"
python3 scripts/security_baseline.py "$out"
