#!/usr/bin/env bash
# Primera prueba de arranque de Skyward Sword recompilado en la PC (WSL).
#
#   bash scripts/arrancar.sh [carpeta DATA del disco]     # por omisión /mnt/c/juegos/SOUP01/DATA
#   TIEMPO=120 bash scripts/arrancar.sh                   # cortar a los 120 s (0 = sin límite)
#
# Usa una configuración propia junto al ejecutable (portable.txt + UserData/),
# así no toca la de Mario Kart. Todo lo que imprime queda en
# <build>/skyward_arranque.log y al final se muestra lo último.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
JUEGO="${JUEGO:-SOUP01}"
DATA="${1:-/mnt/c/juegos/$JUEGO/DATA}"
DATA="$(cd "$DATA" && pwd)"
for f in sys/boot.bin sys/fst.bin sys/main.dol files/rels.arc; do
  [ -s "$DATA/$f" ] || { echo "falta o está vacío $DATA/$f"; exit 1; }
done
ID=$(head -c 6 "$DATA/sys/boot.bin" 2>/dev/null)
[ "$ID" = "$JUEGO" ] || { echo "el disco dice '$ID' y la traducción es de $JUEGO"; exit 1; }
WS="${WS:-/mnt/c/tuna-kart/third_party/wiicompiled-tuna}"
BUILD="${BUILD_DIR:-$(cd "$WS/../.." && pwd)/build-skyward-$(uname -m)}"
BUILD="$(cd "$BUILD" && pwd)"
BIN=$(find "$BUILD" -maxdepth 2 -type f -name WiiCompiled -print -quit)
[ -n "$BIN" ] || { echo "no hay ejecutable en $BUILD: corre scripts/compilar.sh"; exit 1; }
DIR=$(dirname "$BIN")
bash "$ROOT/packaging/portmaster/tunaskyward/configurar.sh" "$DIR" "$DATA"
LOG="$BUILD/skyward_arranque.log"
T="${TIEMPO:-0}"
case "$T" in ''|*[!0-9]*) echo "TIEMPO debe ser un número entero de segundos (0 = sin límite)"; exit 1 ;; esac
echo "== arrancando $BIN (registro en $LOG; límite ${T} s; Ctrl+C para cortar)"
t0=$(date +%s)
rc=0
(cd "$DIR" && timeout -k 5 "$T" "$BIN" > "$LOG" 2>&1) || rc=$?
if [ "$rc" -eq 86 ]; then
  echo "== Ayuda de MotionPlus solicitada. Consulta docs/CONTROLES.md. Se vuelve al título."
  restante=$T
  if [ "$T" != 0 ]; then
    restante=$(( T - $(date +%s) + t0 ))
    if [ "$restante" -le 0 ]; then exit 124; fi
  fi
  rc=0
  (cd "$DIR" && timeout -k 5 "$restante" "$BIN" >> "$LOG" 2>&1) || rc=$?
fi
dur=$(( $(date +%s) - t0 ))
if [ "$T" != "0" ] && [ "$rc" -eq 124 ]; then
  echo "== lo cortó el límite de tiempo (${dur} s de ${T} s)"
else
  echo "== salió con código $rc tras ${dur} s"
fi
tail -25 "$LOG"
exit "$rc"
