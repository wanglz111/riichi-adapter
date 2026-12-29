#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -x ./uv ]; then
    export PATH="$PWD:$PATH"
fi
if ! command -v uv >/dev/null; then
    echo 'Install uv or download the release for your platform.' >&2
    exit 1
fi
if [ ! -d runtime ]; then
    uv run --no-project --python 3.12 --with cmake build_runtime.py
fi
if [ ! -x .venv/bin/python ]; then
    uv venv --python 3.12 .venv
fi
if ! cmp -s requirements.txt .venv/installed.txt; then
    uv pip install --python .venv/bin/python --torch-backend cpu -r requirements.txt
    cp requirements.txt .venv/installed.txt
fi
exec .venv/bin/python -B server.py "$@"
