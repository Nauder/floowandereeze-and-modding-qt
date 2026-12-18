# Floowandereeze & Modding

A modding tool for Yu-Gi-Oh! Master Duel, built with PySide6 (Qt6) for Windows. A successor to the original Tkinter
[Floowandereeze & Modding](https://github.com/Nauder/floowandereeze-and-modding).

[![Pylint](https://github.com/Nauder/floowandereeze-and-modding-qt/actions/workflows/pylint.yml/badge.svg)](https://github.com/Nauder/floowandereeze-and-modding-qt/actions/workflows/pylint.yml)
[![Black](https://github.com/Nauder/floowandereeze-and-modding-qt/actions/workflows/black.yml/badge.svg)](https://github.com/Nauder/floowandereeze-and-modding-qt/actions/workflows/black.yml)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)

[![Python](https://img.shields.io/badge/python-3.8+-blue.svg?logo=python&logoColor=white)](https://www.python.org)
[![PySide6](https://img.shields.io/badge/PySide6-6.7.2-41CD52.svg?logo=qt&logoColor=white)](https://doc.qt.io/qtforpython-6/)
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0.34-29B6F6.svg?logo=sqlalchemy&logoColor=white)](https://www.sqlalchemy.org)
[![UnityPy](https://img.shields.io/badge/UnityPy-1.25.2-000000.svg?logo=unity&logoColor=white)](https://github.com/K0lb3/UnityPy)
[![Windows](https://img.shields.io/badge/Windows-10+-0078D6.svg?logo=windows&logoColor=white)](https://www.microsoft.com/windows)

## Table of Contents

- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Usage](#usage)
- [Documentation](docs/README.md)
- [Project Structure](#project-structure)
- [Development](#development)
- [Building](#building)
- [License](#license)
- [Credits](#credits)

## Features

- Unity asset texture extraction and manipulation, including:
  - Card Art
  - Card Face
  - Card Sleeve
  - Duel Field
  - Home Background
  - Home Wallpaper
  - Player Icon
- Background music replacement with previews and custom loop points
- Card name and description editing
- Customizable compression and mipmap count for created assets

## Requirements

- Windows 10 or later
- Python 3.8 or later (only for development)
- Yu-Gi-Oh! Master Duel installed with the in-game download

## Installation

For end-user documentation, refer to the [documentation](https://nauder.github.io/floowandereeze-and-modding-qt).

1. Clone the repository:

    ```bash
    git clone https://github.com/Nauder/floowandereeze-and-modding-qt.git
    cd floowandereeze-and-modding-qt
    ```

2. Create and activate a virtual environment:

    ```bash
    python -m venv .venv
    .venv\Scripts\activate
    ```

    On Linux, activate it with `source .venv/bin/activate` instead.

3. Install dependencies:

    ```bash
    pip install -r requirements.txt
    ```

4. (Optional) Install docs dependencies:

    ```bash
    pip install -r requirements-docs.txt
    ```

## Usage

### Running the development environment

```powershell
.\dev.ps1
```

This script will:

- Activate the virtual environment
- Compile Qt UI files and resources using `build_qt.ps1`
- Launch the application

On Linux, run `./dev.sh` instead (see [Linux scripts](#linux-scripts)).

Note: The `build_qt.ps1` script is used to:

- Compile Qt resource files (`.qrc`) into Python modules
- Convert Qt Designer UI files (`.ui`) into Python code
- These steps are necessary for the application to run properly

### Running the documentation

```bash
mkdocs serve
```

This will serve the documentation in the `docs/` directory at <https://localhost:8000>

## Project Structure

```txt
floo-qt/
├── pages/            # Main application pages and windows
│   └── models/       # Asset List Models for data pages
├── widgets/          # Custom Qt widgets
├── services/         # Core functionality services
├── util/             # Utility functions and helpers
├── database/         # Database models and operations
├── unity/            # Unity asset handling
├── dialogs/          # Custom dialog windows
├── qtdesigner/       # Qt Designer UI files
│   ├── ui/           # UI files (.ui)
│   └── images/       # Application images and resources
├── main.py           # Application entry point
├── requirements.txt  # Python dependencies
├── build.ps1         # Build script for executable
├── build_qt.ps1      # Qt UI compilation script
├── dev.ps1           # Development environment script
├── run_tests.ps1     # Lint and formatting checks
└── *.sh              # Linux equivalents of the PowerShell scripts
```

## Development

To recreate the guide images from the running app and your development database, see [Documentation screenshots](docs/development/screenshots.md).

- The project uses PySide6 for the GUI, with Pyside Designer ui files
- SQLAlchemy for database operations
- UnityPy for Unity asset handling
- Various other utilities for file processing and data manipulation
- Currently, development is focused on Windows, as that is the main supported desktop OS for Master Duel

## Building

To create a standalone executable:

```powershell
.\build.ps1
```

This script will:

1. Compile Qt UI files and resources using `build_qt.ps1`
2. Create a single-file executable using PyInstaller
3. Include necessary dependencies and UnityPy assets
4. Generate the executable in the `dist` directory

## Linux scripts

Each PowerShell script has a Bash equivalent, for developing and testing on Linux:

| Windows | Linux | Purpose |
|---|---|---|
| `.\dev.ps1` | `./dev.sh` | Compile the UI and start the application |
| `.\build_qt.ps1` | `./build_qt.sh` | Compile Qt resources and `.ui` files into `pages/ui/` |
| `.\run_tests.ps1` | `./run_tests.sh` | Run pylint and the black formatting check |
| `.\build.ps1` | `./build.sh` | Build a single-file Linux executable in `dist/` |

The Linux scripts activate `.venv` themselves unless a virtual environment is already active.
`./run_tests.sh` exits with an error if either check fails. `./build.sh` leaves out the `.ico`
icon, which PyInstaller only applies to Windows builds.

## License

This project is licensed under the terms specified in the LICENSE file.

## Credits

- [Akintos](https://gist.github.com/akintos/04e2494c62184d2d4384078b0511673b)
and [Timelic](https://github.com/timelic/master-duel-chinese-translation-switch) for the decoding and encoding scripts.
