#!/usr/bin/env bats

setup() {
  export reports="$BATS_TEST_TMPDIR/reports"

  function docker() {
    [[ -z "${inspect_error:-}" ]] || return 6
    echo "sha256:example 5242880"
  }

  function trivy() {
    case "$1:$3" in
      image:docker)
        [[ "$*" == *"--exit-code 0"* && "${!#}" == sha256:example ]] || return 9
        [[ -z "${scan_error:-}" ]] || return 7
        echo "$report" > "$reports/trivy.json"
        ;;
      convert:cyclonedx)
        echo '{"bomFormat":"CycloneDX","components":[{}]}' > "$reports/sbom.cdx.json"
        ;;
      convert:sarif)
        echo '{"version":"2.1.0","runs":[{}]}' > "$reports/trivy.sarif"
        ;;
      *) return 8 ;;
    esac
  }
  export -f docker trivy
}

@test "scan reports fixed and unfixed findings without failing" {
  export report='{"Results":[{"Type":"os","Packages":[{"Name":"example","Version":"1"}],"Vulnerabilities":[{"Severity":"HIGH"},{"Severity":"HIGH","FixedVersion":"2"}]}]}'
  run bash scripts/scan_image.sh "$reports"
  [ "$status" -eq 0 ]
  [[ "$output" == *"| HIGH | 2 | 1 |"* ]]
  [[ "$output" == *"5 MiB"* ]]
}

@test "scan accepts packages with zero findings" {
  export report='{"Results":[{"Type":"os","Packages":[{"Name":"example","Version":"1"}]}]}'
  run bash scripts/scan_image.sh "$reports"
  [ "$status" -eq 0 ]
  [[ "$output" == *"| CRITICAL | 0 | 0 |"* ]]
}

@test "scan rejects an empty package inventory" {
  export report='{"Results":[]}'
  run bash scripts/scan_image.sh "$reports"
  [ "$status" -ne 0 ]
  [ ! -f "$reports/summary.md" ]
}

@test "scan propagates scanner errors" {
  export scan_error=1
  run bash scripts/scan_image.sh "$reports"
  [ "$status" -eq 7 ]
}

@test "scan stops when Docker cannot inspect the image" {
  export inspect_error=1
  run bash scripts/scan_image.sh "$reports"
  [ "$status" -eq 6 ]
  [ ! -f "$reports/trivy.json" ]
}
