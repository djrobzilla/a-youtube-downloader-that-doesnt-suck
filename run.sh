#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
    echo "First run: creating virtualenv and installing dependencies…"
    if command -v uv >/dev/null 2>&1; then
        uv venv -q --seed .venv
    else
        python3 -m venv .venv
    fi
    .venv/bin/pip install -q --upgrade pip
    .venv/bin/pip install -q -r requirements.txt
fi
exec .venv/bin/python -m yta
