#!/usr/bin/env bash
# Generate one set of reports from the exact local image under test.
set -euo pipefail
image=${LOCALSTACK_IMAGE:-nimbora-community:4.22.0-alpha.2}
out=${1:-target/security}
mkdir -p "$out"
metadata=$(docker image inspect --format '{{.Id}} {{.Size}}' "$image")
read -r id size <<< "$metadata"
export TRIVY_DISABLE_TELEMETRY=true
trivy image --image-src docker --scanners vuln --list-all-pkgs --exit-code 0 \
  --timeout 15m --no-progress --format json --output "$out/trivy.json" "$id"
trivy convert --format cyclonedx --output "$out/sbom.cdx.json" "$out/trivy.json"
trivy convert --format sarif --output "$out/trivy.sarif" "$out/trivy.json"
jq -e '.bomFormat == "CycloneDX" and (.components | length > 0)' "$out/sbom.cdx.json" >/dev/null
jq -e '.version == "2.1.0" and (.runs | length > 0)' "$out/trivy.sarif" >/dev/null
jq '[.Results[] | .Type as $type | .Packages[]? |
    {type: $type, name: .Name, version: .Version, purl: .Identifier.PURL}] | unique' \
    "$out/trivy.json" > "$out/packages.json"
jq -e 'length > 0' "$out/packages.json" >/dev/null
{
  echo '## Nimbora-Community image scan'
  echo
  printf 'Image ID `%s`\n' "$id"
  echo
  echo "Local image size $((size / 1048576)) MiB"
  echo
  echo "Distinct package records $(jq length "$out/packages.json")"
  echo
  echo '| Severity | Findings | With a fix |'
  echo '| --- | ---: | ---: |'
  jq -r '[.Results[].Vulnerabilities[]?] as $all |
    ["CRITICAL","HIGH","MEDIUM","LOW","UNKNOWN"][] as $severity |
    [$all[] | select((.Severity // "UNKNOWN") == $severity)] as $rows |
    "| \($severity) | \($rows | length) | \([$rows[] | select((.FixedVersion // "") != "")] | length) |"' "$out/trivy.json"
  echo
  echo 'Critical findings block publication. Counts include each affected package occurrence.'
  jq -r '
    [.Results[].Vulnerabilities[]? |
      select(.Severity == "HIGH" and (.FixedVersion // "") != "")] |
    group_by(.PkgName, .InstalledVersion, .FixedVersion, .VulnerabilityID) |
    if length > 0 then
      "", "### High findings with listed fixes", "",
      "| Package | Installed | Listed fix | Advisory | Occurrences |",
      "| --- | --- | --- | --- | ---: |",
      (.[] | length as $count | .[0] |
        [.PkgName, .InstalledVersion, .FixedVersion, .VulnerabilityID, $count] |
        map(tostring | @html | gsub("[|\\r\\n]"; " ")) | "| " + join(" | ") + " |")
    else empty end' "$out/trivy.json"
} > "$out/summary.md"
cat "$out/summary.md"
