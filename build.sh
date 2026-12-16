#!/usr/bin/env bash
# Linux equivalent of build.ps1: build a single-file executable in dist/.
set -euo pipefail
cd "$(dirname "$0")"

# Use the project's virtual environment unless one is already active.
if [ -z "${VIRTUAL_ENV:-}" ] && [ -f ./.venv/bin/activate ]; then
    # shellcheck source=/dev/null
    source ./.venv/bin/activate
fi

./build_qt.sh

# --icon is left out: PyInstaller only applies .ico icons to Windows builds.
python -m PyInstaller \
    --clean \
    --onefile \
    --noconsole \
    --collect-all "UnityPy" \
    --collect-all "av" \
    --collect-binaries "fmod_toolkit" \
    --collect-data "archspec" \
    --hidden-import "fastparquet" \
    --hidden-import "numpy._core._exceptions" \
    --name "Floowandereeze & Modding" \
    ./main.py
