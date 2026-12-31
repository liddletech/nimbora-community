#!/usr/bin/env bash
# Each check owns its containers and volumes. Limit concurrency to two suites.
set -euo pipefail

run_check() {
    local name=$1 start=$SECONDS result=0
    bash "scripts/test_${name}.sh" || result=$?
    echo "$name finished in $((SECONDS - start))s (exit $result)"
    if [[ -n ${GITHUB_STEP_SUMMARY:-} ]]; then
        printf -- '- %s took %ss (exit %s)\n' "$name" "$((SECONDS - start))" "$result" >> "$GITHUB_STEP_SUMMARY"
    fi
    return "$result"
}

run_check persistence &
recovery_pid=$!
status=0
for check in runtime_dependencies persistence_disabled dynamodbstreams_persistence; do
    run_check "$check" || status=1
done
wait "$recovery_pid" || status=1
exit "$status"
