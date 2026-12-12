#!/usr/bin/env bash
# Fase 2, paso 1: qué sustituciones nativas del runtime de WiiCompiled (hechas
# para Mario Kart Wii) tienen equivalente en Skyward Sword, y dónde están en tu
# disco las variables del SDK que usan (MKW_GADDR).
#
#   bash scripts/hle_inventario.sh
#
# Variables (con sus valores por omisión):
#   JUEGO=SOUP01
#   DISCO=/mnt/c/juegos/SOUP01/DATA                 tu Skyward Sword extraído
#   MKW=/mnt/c/tuna-kart/MKWii                      tu Mario Kart Wii extraído (cualquier región)
#   WS=/mnt/c/tuna-kart/third_party/wiicompiled-tuna
# Salida (deriva de tus discos: no se sube): config/$JUEGO/hle.md, hle.json, xref.md, xref.json
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
JUEGO="${JUEGO:-SOUP01}"
DISCO="${DISCO:-/mnt/c/juegos/$JUEGO/DATA}"
MKW="${MKW:-/mnt/c/tuna-kart/MKWii}"
WS="${WS:-/mnt/c/tuna-kart/third_party/wiicompiled-tuna}"
CFG="$ROOT/config/$JUEGO"
MKWSYM="$ROOT/third_party/mkw/config/RMCP01/symbols.txt"
[ -f "$CFG/symbols.txt" ] || { echo "falta $CFG/symbols.txt (tools/ss_puerto_simbolos.py)"; exit 1; }
[ -f "$MKWSYM" ] || { echo "falta $MKWSYM (bash scripts/fetch_sources.sh)"; exit 1; }
[ -d "$WS/runtime/src" ] || { echo "falta $WS/runtime (scripts/fetch_sources.sh de tuna-kart)"; exit 1; }
python3 "$ROOT/tools/runtime/hle_remap.py" "$WS/runtime" "$CFG/symbols.txt" --mkw-symbols "$MKWSYM" \
  --juego "$JUEGO" --md "$CFG/hle.md" --json "$CFG/hle.json"
python3 "$ROOT/tools/runtime/xref_gaddr.py" --workspace "$WS" --mkw-dol "$MKW" --mkw-symbols "$MKWSYM" \
  --dol "$DISCO" --symbols "$CFG/symbols.txt" --json "$CFG/xref.json" --md "$CFG/xref.md"
echo "== informes: config/$JUEGO/hle.md y config/$JUEGO/xref.md"
