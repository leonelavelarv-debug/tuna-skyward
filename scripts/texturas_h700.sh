#!/usr/bin/env bash
# Construir solo los recursos gráficos, desde una carpeta DATA de SOUP01.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="${1:-/mnt/c/juegos/SOUP01/DATA}"
COLOR="${TUNA_COLOR:-auto}"
python3 "$ROOT/skyward.py" texturas "$DATA" --color "$COLOR" -o "$ROOT/build-gpu/texturas.tgx"
