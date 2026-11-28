#!/usr/bin/env bash
# Opens the Polypost desktop app with the virtual environment's Python.
DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
cd "$DIR" && exec "$DIR/.venv/bin/python" -m polypost.gui "$@"
