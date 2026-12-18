#!/usr/bin/env bash
# Linux equivalent of run_tests.ps1: lint with pylint and check formatting.
# Both checks always run; the script fails if either one fails.
set -uo pipefail
cd "$(dirname "$0")"

# Use the project's virtual environment unless one is already active.
if [ -z "${VIRTUAL_ENV:-}" ] && [ -f ./.venv/bin/activate ]; then
    # shellcheck source=/dev/null
    source ./.venv/bin/activate
fi

echo "Running tests..."
status=0

# Quoted so pylint expands the pattern itself, as it does from PowerShell.
pylint '**/*.py' \
    --ignore-paths=qtdesigner/,local/,pages/ui/ \
    --disable=import-error \
    --fail-under=8 || status=1

black ./pages/ --check || status=1

echo "Tests finished"
exit "$status"
