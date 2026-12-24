#!/usr/bin/env bash
# trinity-wrapper.sh — symlinked to ~/.local/bin/trinity.
# Activates the managed venv and execs the real trinity CLI.

TRINITY_HOME="${TRINITY_HOME:-$HOME/.trinity}"
VENV="$TRINITY_HOME/.venv"

if [[ ! -d "$VENV" ]]; then
    echo "trinity: venv not found at $VENV" >&2
    echo "Re-run the installer: curl -fsSL https://your_name.github.io/trinity/install.sh | bash" >&2
    exit 1
fi

exec "$VENV/bin/trinity" "$@"
