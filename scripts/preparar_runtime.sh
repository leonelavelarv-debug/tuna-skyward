#!/usr/bin/env bash
# Fase 2, paso 2: copia del runtime de WiiCompiled (la de Tuna Kart) llevada a tu
# Skyward Sword: sustituciones nativas y variables en sus direcciones, kFacts,
# ventana de los RELs y tuna_rel. No toca runtime/ (el de Mario Kart).
#
#   bash scripts/preparar_runtime.sh
#
# Antes: scripts/hle_inventario.sh (config/$JUEGO/xref.json) y rel_prelink.py.
# Variables: JUEGO=SOUP01, PRE=/mnt/c/juegos/$JUEGO/tuna,
#            WS=/mnt/c/tuna-kart/third_party/wiicompiled-tuna
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
JUEGO="${JUEGO:-SOUP01}"
PRE="${PRE:-/mnt/c/juegos/$JUEGO/tuna}"
WS="${WS:-/mnt/c/tuna-kart/third_party/wiicompiled-tuna}"
CFG="$ROOT/config/$JUEGO"
for f in "$CFG/symbols.txt" "$CFG/xref.json" "$PRE/rel_slots.json"; do
  [ -f "$f" ] || { echo "falta $f"; exit 1; }
done
python3 "$ROOT/tools/runtime/ss_runtime.py" --workspace "$WS" --symbols "$CFG/symbols.txt" \
  --xref "$CFG/xref.json" --mkw-symbols "$ROOT/third_party/mkw/config/RMCP01/symbols.txt" \
  --slots "$PRE/rel_slots.json" --juego "$JUEGO" --estricto
echo "== siguiente: bash scripts/compilar.sh (vuelve a traducir: cambiaron las sustituciones)"
