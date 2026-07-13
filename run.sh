#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
    echo "First run: creating virtualenv and installing dependencies…"
    # A failed bootstrap must not leave a half-built .venv behind, or every
    # later run would skip setup and crash confusingly.
    trap 'rm -rf .venv; echo "Setup failed — removed incomplete .venv. Fix the error above and re-run." >&2' ERR
    if command -v uv >/dev/null 2>&1; then
        uv venv -q --seed .venv
    else
        python3 -m venv .venv
    fi
    .venv/bin/pip install -q --upgrade pip
    .venv/bin/pip install -q -r requirements.txt
    trap - ERR
fi
exec .venv/bin/python -m yta
