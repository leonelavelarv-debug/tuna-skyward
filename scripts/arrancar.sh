#!/usr/bin/env bash
# Primera prueba de arranque de Skyward Sword recompilado en la PC (WSL).
#
#   bash scripts/arrancar.sh [carpeta DATA del disco]     # por omisión /mnt/c/juegos/SOUP01/DATA
#   TIEMPO=120 bash scripts/arrancar.sh                   # cortar a los 120 s (0 = sin límite)
#
# Usa una configuración propia junto al ejecutable (portable.txt + UserData/),
# así no toca la de Mario Kart. Todo lo que imprime queda en
# <build>/skyward_arranque.log y al final se muestra lo último.
set -uo pipefail
JUEGO="${JUEGO:-SOUP01}"
DATA="${1:-/mnt/c/juegos/$JUEGO/DATA}"
DATA="$(cd "$DATA" && pwd)"
[ -f "$DATA/sys/fst.bin" ] && [ -d "$DATA/files" ] || { echo "$DATA no es un disco extraído (falta sys/fst.bin o files/)"; exit 1; }
ID=$(head -c 6 "$DATA/sys/boot.bin" 2>/dev/null)
[ "$ID" = "$JUEGO" ] || echo "aviso: el disco dice '$ID' (esta traducción es de $JUEGO)"
WS="${WS:-/mnt/c/tuna-kart/third_party/wiicompiled-tuna}"
BUILD="${BUILD_DIR:-$(cd "$WS/../.." && pwd)/build-skyward-$(uname -m)}"
BIN=$(find "$BUILD" -maxdepth 2 -type f -name WiiCompiled | head -1)
[ -n "$BIN" ] || { echo "no hay ejecutable en $BUILD: corre scripts/compilar.sh"; exit 1; }
DIR=$(dirname "$BIN")
touch "$DIR/portable.txt"
mkdir -p "$DIR/UserData"
CONF="$DIR/UserData/Config.toml"
if ! grep -q "dvd_root" "$CONF" 2>/dev/null; then
  printf '[paths]\ndvd_root = "%s"\n\n[video]\nwidescreen = false\n' "$DATA" > "$CONF"
fi
LOG="$BUILD/skyward_arranque.log"
T="${TIEMPO:-0}"
case "$T" in ''|*[!0-9]*) echo "TIEMPO debe ser un número entero de segundos (0 = sin límite)"; exit 1 ;; esac
echo "== arrancando $BIN (registro en $LOG; límite ${T} s; Ctrl+C para cortar)"
t0=$(date +%s)
(cd "$DIR" && timeout "$T" "$BIN" > "$LOG" 2>&1)
rc=$?
dur=$(( $(date +%s) - t0 ))
if [ "$T" != "0" ] && [ "$dur" -ge $(( T - 1 )) ]; then
  echo "== lo cortó el límite de tiempo (${dur} s de ${T} s)"
else
  echo "== salió con código $rc tras ${dur} s"
fi
tail -25 "$LOG"
