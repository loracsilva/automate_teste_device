#!/usr/bin/env bash
# Switch the active ARTEMIS model preset and restart the daemon.
#
# Usage: scripts/switch-model.sh <preset>
# Presets live as files in config/models/<preset>.jsonc
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
MODELS_DIR="$ROOT_DIR/config/models"
ACTIVE_LINK="$ROOT_DIR/config/artemis.jsonc"

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 <preset>" >&2
  echo "Available presets:" >&2
  for f in "$MODELS_DIR"/*.jsonc; do
    echo "  - $(basename "${f%.jsonc}")" >&2
  done
  exit 1
fi

PRESET="$1"
TARGET="$MODELS_DIR/$PRESET.jsonc"

if [[ ! -f "$TARGET" ]]; then
  echo "Unknown preset: $PRESET" >&2
  echo "Available presets:" >&2
  for f in "$MODELS_DIR"/*.jsonc; do
    echo "  - $(basename "${f%.jsonc}")" >&2
  done
  exit 1
fi

ln -sf "$TARGET" "$ACTIVE_LINK"
echo "Active model preset -> $PRESET ($TARGET)"

export PATH="$HOME/.local/bin:$PATH"
cd "$ROOT_DIR"
uv run artemis restart
