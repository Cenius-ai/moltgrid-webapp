#!/usr/bin/env bash
# MoltGrid setup. Installs nothing at runtime (the tool is stdlib-only), verifies
# the interpreter, and installs the test runner only when it is missing.
# It never starts the tool and never starts a server: setup must exit.
set -euo pipefail

cd "$(dirname "$0")"

PY=python3
if ! command -v "$PY" >/dev/null 2>&1; then
    echo "error: python3 is not on PATH - install Python 3.9+ (see INSTALL.md)" >&2
    exit 1
fi

if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
    echo "error: MoltGrid needs Python 3.9 or newer (found $("$PY" -V 2>&1))" >&2
    exit 1
fi

if ! "$PY" -c 'import pytest' >/dev/null 2>&1; then
    echo "Installing the test runner (pytest) ..."
    "$PY" -m pip install --upgrade pip setuptools wheel
    "$PY" -m pip install -r requirements.txt
fi

"$PY" -c 'import moltdgrid; print("MoltGrid " + moltdgrid.__version__ + " ready")'
"$PY" moltdgrid.py --version
echo "Setup complete. Try: python3 moltdgrid.py --help"
echo "Run the demo:      sh demo.sh"
echo "Run the tests:     python3 -m pytest"
