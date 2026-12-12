#!/usr/bin/env bash
# Junta en un solo archivo lo que hace falta para revisar un arranque:
# pila de los hilos (volcar_hilos.sh), principio y final del registro y PORT.md.
#
#   bash scripts/diagnostico.sh                 # usa lo último que hay
#   HILOS=1 bash scripts/diagnostico.sh         # antes corre volcar_hilos.sh
#
# Sale: C:\Users\<tú>\Downloads\skyward_diagnostico.txt (o SALIDA=...).
set -uo pipefail
JUEGO="${JUEGO:-SOUP01}"
WS="${WS:-/mnt/c/tuna-kart/third_party/wiicompiled-tuna}"
BUILD="${BUILD_DIR:-$(cd "$WS/../.." && pwd)/build-skyward-$(uname -m)}"
PORT="$WS/runtime-skyward-$(echo "$JUEGO" | tr 'A-Z' 'a-z')/PORT.md"
WINUSER="${WINUSER:-$(cmd.exe /c 'echo %USERNAME%' 2>/dev/null | tr -d '\r')}"
SALIDA="${SALIDA:-/mnt/c/Users/${WINUSER:-Abarr}/Downloads/skyward_diagnostico.txt}"
[ "${HILOS:-0}" = 1 ] && bash "$(dirname "$0")/volcar_hilos.sh"
{
  echo "=== HILOS"; cat "$BUILD/skyward_hilos.txt" 2>&1; echo
  echo "=== ARRANQUE inicio"; head -150 "$BUILD/skyward_arranque.log" 2>&1; echo
  echo "=== ARRANQUE final"; tail -150 "$BUILD/skyward_arranque.log" 2>&1; echo
  echo "=== PORT.md"; cat "$PORT" 2>&1
} > "$SALIDA"
echo "listo: $SALIDA"
