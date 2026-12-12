#!/usr/bin/env bash
# Cuando el arranque se queda quieto: arranca el juego, espera y saca con gdb
# la pila de TODOS los hilos (dónde está cada uno: el traducido lleva la
# dirección del juego en el nombre de la función). Luego lo cierra.
#
#   bash scripts/volcar_hilos.sh          # espera 40 s
#   ESPERA=90 bash scripts/volcar_hilos.sh
#
# Necesita gdb (sudo apt-get install -y gdb) y pide la contraseña de WSL una
# vez (sudo), porque Ubuntu no deja engancharse a otro proceso sin permiso.
# Sale: <build>/skyward_hilos.txt (completo) y un resumen en pantalla.
set -uo pipefail
JUEGO="${JUEGO:-SOUP01}"
DATA="${DATA:-/mnt/c/juegos/$JUEGO/DATA}"
WS="${WS:-/mnt/c/tuna-kart/third_party/wiicompiled-tuna}"
BUILD="${BUILD_DIR:-$(cd "$WS/../.." && pwd)/build-skyward-$(uname -m)}"
ESPERA="${ESPERA:-40}"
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
OUT="$BUILD/skyward_hilos.txt"
sudo -v || exit 1
cd "$DIR"
"$BIN" > "$LOG" 2>&1 &
PID=$!
echo "== arrancado (pid $PID); espero ${ESPERA} s y saco las pilas"
sleep "$ESPERA"
if ! kill -0 "$PID" 2>/dev/null; then
  echo "== el juego ya había terminado: no se queda quieto, se cierra. Últimas líneas:"
  tail -25 "$LOG"
  exit 0
fi
sudo gdb -p "$PID" -batch -nx -ex "set pagination off" -ex "set print frame-arguments none" \
  -ex "info threads" -ex "thread apply all bt 30" > "$OUT" 2>&1
kill "$PID" 2>/dev/null; sleep 1; kill -9 "$PID" 2>/dev/null
echo "== pilas en $OUT ($(grep -c '^Thread ' "$OUT") hilos). Resumen (funciones del juego o del runtime de cada hilo):"
awk '/^Thread /{print; n=0; next} /^#/{ if (n<8) { sub(/ \(.*$/, ""); print "   " $0 }; n++ }' "$OUT" | head -120
echo "== últimas líneas del registro:"
tail -8 "$LOG"
