#!/bin/sh
# Run the product picker with the project's virtualenv if it exists (npm run setup creates it).
cd "$(dirname "$0")/.." || exit 1
if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi
if [ "$1" = "test" ]; then shift; exec "$PY" -m unittest discover -s picker/tests -t . "$@"; fi
exec "$PY" -m picker "$@"
