#!/usr/bin/env bash
# Cuando el juego corre pero no avanza (pantalla negra, nada responde):
# arranca el juego, espera y toma varias fotos de las pilas con gdb para ver
# en qué funciones del juego pasa el tiempo, con sus nombres.
#
#   bash scripts/muestrear.sh                 # espera 45 s, 20 muestras
#   ESPERA=90 MUESTRAS=30 bash scripts/muestrear.sh
#
# Necesita gdb y pide la contraseña de WSL (sudo). Sale:
# C:\Users\<tú>\Downloads\skyward_muestras.txt (informe + final del registro).
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
JUEGO="${JUEGO:-SOUP01}"
DATA="${DATA:-/mnt/c/juegos/$JUEGO/DATA}"
WS="${WS:-/mnt/c/tuna-kart/third_party/wiicompiled-tuna}"
BUILD="${BUILD_DIR:-$(cd "$WS/../.." && pwd)/build-skyward-$(uname -m)}"
PID_NAME="skyward-$(echo "$JUEGO" | tr 'A-Z' 'a-z')"
ESPERA="${ESPERA:-45}"
MUESTRAS="${MUESTRAS:-20}"
WINUSER="${WINUSER:-$(cmd.exe /c 'echo %USERNAME%' 2>/dev/null | tr -d '\r')}"
SALIDA="${SALIDA:-/mnt/c/Users/${WINUSER:-Abarr}/Downloads/skyward_muestras.txt}"
command -v gdb >/dev/null || { echo "falta gdb: sudo apt-get install -y gdb"; exit 1; }
BIN=$(find "$BUILD" -maxdepth 2 -type f -name WiiCompiled | head -1)
[ -n "$BIN" ] || { echo "no hay ejecutable en $BUILD: corre scripts/compilar.sh"; exit 1; }
DIR=$(dirname "$BIN")
touch "$DIR/portable.txt"
mkdir -p "$DIR/UserData"
CONF="$DIR/UserData/Config.toml"
grep -q "dvd_root" "$CONF" 2>/dev/null || \
  printf '[paths]\ndvd_root = "%s"\n\n[video]\nwidescreen = false\n' "$DATA" > "$CONF"
LOG="$BUILD/skyward_arranque.log"
TMP="$BUILD/muestras"
rm -rf "$TMP"; mkdir -p "$TMP"
sudo -v || exit 1
cd "$DIR"
"$BIN" > "$LOG" 2>&1 &
PID=$!
echo "== arrancado (pid $PID); espero ${ESPERA} s y tomo ${MUESTRAS} muestras"
sleep "$ESPERA"
for i in $(seq -w 1 "$MUESTRAS"); do
  kill -0 "$PID" 2>/dev/null || { echo "== el juego terminó antes de la muestra $i"; break; }
  sudo gdb -p "$PID" -batch -nx -ex "set pagination off" -ex "set print frame-arguments none" \
    -ex "thread apply all bt 40" > "$TMP/m$i.txt" 2>&1
  sleep 0.5
done
kill "$PID" 2>/dev/null; sleep 1; kill -9 "$PID" 2>/dev/null
python3 "$ROOT/tools/runtime/muestras.py" "$TMP" --map "$WS/projects/$PID_NAME/MAP.txt" -o "$TMP/informe.txt"
{ cat "$TMP/informe.txt"; echo; echo "=== REGISTRO (final)"; tail -120 "$LOG"; } > "$SALIDA"
echo "listo: $SALIDA"
