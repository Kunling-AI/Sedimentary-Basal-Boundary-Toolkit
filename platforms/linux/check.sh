#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
if [ -x "$ROOT/.venv/bin/python" ]; then
    PYTHON="$ROOT/.venv/bin/python"
else
    PYTHON=""
    for candidate in python3.12 python3 python; do
        if command -v "$candidate" >/dev/null 2>&1; then
            if "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
                PYTHON=$(command -v "$candidate")
                break
            fi
        fi
    done
    if [ -z "$PYTHON" ]; then
        echo "Install Python 3.10 or newer (3.12 recommended), then retry." >&2
        exit 1
    fi
fi
exec "$PYTHON" -X utf8 -B "$ROOT/tools/manage.py" check "$@"
