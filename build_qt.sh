#!/usr/bin/env bash
# Linux equivalent of build_qt.ps1: compile Qt resources and .ui files.
set -euo pipefail
cd "$(dirname "$0")"

# Use the project's virtual environment unless one is already active.
if [ -z "${VIRTUAL_ENV:-}" ] && [ -f ./.venv/bin/activate ]; then
    # shellcheck source=/dev/null
    source ./.venv/bin/activate
fi

# Compile the resource file
pyside6-rcc ./qtdesigner/resources.qrc -o ./pages/ui/resources_rc.py

# Convert all .ui files to Python files
ui_dir="./qtdesigner/ui"
output_dir="./pages/ui"
for input_file in "$ui_dir"/*.ui; do
    base_name="$(basename "$input_file" .ui)"
    # Special case for mainwindow.ui to match the import
    if [ "$base_name" = "mainwindow" ]; then
        base_name="main_window"
    fi
    output_file="$output_dir/$base_name.py"
    pyside6-uic "$input_file" -o "$output_file" --from-imports
    echo "Converted $input_file to $output_file"
done
