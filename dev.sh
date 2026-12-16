#!/usr/bin/env bash
# Linux equivalent of dev.ps1: compile the UI and start the application.
set -euo pipefail
cd "$(dirname "$0")"

# Use the project's virtual environment unless one is already active.
if [ -z "${VIRTUAL_ENV:-}" ] && [ -f ./.venv/bin/activate ]; then
    # shellcheck source=/dev/null
    source ./.venv/bin/activate
fi

./build_qt.sh

echo "Starting the application..."

python ./main.py "$@"
