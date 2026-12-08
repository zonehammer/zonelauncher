#!/bin/sh
# Builds dist/ZoneLauncher: one file with Python and Tk inside, so it runs on
# SteamOS, Bazzite and other distros without installing anything.
#
#   sh tools/build.sh
#
# Needs uv (https://docs.astral.sh/uv/; `pip install uv` works too). It brings
# a standalone Python 3.12 (with Tk, built for old glibc), so the result
# doesn't depend on the machine it was built on.
set -eu
cd "$(dirname "$0")/.."

uv python install 3.12
PY=$(uv python find 3.12)
PYLIB=$(dirname "$(dirname "$PY")")/lib

rm -rf .venv-build
uv venv -q -p "$PY" .venv-build
uv pip install -q -p .venv-build/bin/python pyinstaller pillow

# PyInstaller has to find libtcl/libtk next to the standalone Python.
LD_LIBRARY_PATH="$PYLIB" .venv-build/bin/pyinstaller --onefile --windowed --name ZoneLauncher \
    --add-data assets:assets --clean --noconfirm zonelauncher.py

dist/ZoneLauncher --version
echo "Built dist/ZoneLauncher"
