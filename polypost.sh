#!/usr/bin/env bash
# Launcher: runs Polypost with the virtual environment's Python,
# without activating the venv or being in the project folder.
DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
cd "$DIR" && exec "$DIR/.venv/bin/python" -m polypost "$@"
