#!/usr/bin/env bash
# Keep the beta.2 test entry point for existing local workflows.
export LOCALSTACK_IMAGE=${LOCALSTACK_IMAGE:-localstack:4.15.0-beta.2}
exec bash "$(dirname "$0")/test_persistence.sh" "$@"
