#!/usr/bin/env bash
# Runs Polypost's automatic tests. They never use the internet or post anything.
#   ./run-tests.sh                 all the tests
#   ./run-tests.sh -v              all, showing each test's name
#   ./run-tests.sh tests.test_networks.VKTests   only some of them
DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
cd "$DIR" || exit 1
if [[ $# -eq 0 || "$1" == -* ]]; then
    exec "$DIR/.venv/bin/python" -m unittest discover -s tests -t . "$@"
fi
exec "$DIR/.venv/bin/python" -m unittest "$@"
