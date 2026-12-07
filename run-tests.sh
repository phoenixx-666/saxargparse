#!/usr/bin/env bash
# run-tests.sh — run the test suite.
#
#   ./run-tests.sh              plain pytest
#   ./run-tests.sh c            pytest + coverage + htmlcov/
#   ./run-tests.sh c -x -k x    coverage + extra pytest args

set -u
cd "$(dirname "${BASH_SOURCE[0]}")"

PYTHON="${PYTHON:-python}"

case "${1:-}" in
    c|coverage)
        shift
        "$PYTHON" -m pytest --cov=saxargparse \
            --cov-report=term-missing --cov-report=html "$@"
        ;;
    *)
        "$PYTHON" -m pytest "$@"
        ;;
esac
