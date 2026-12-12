#!/usr/bin/env bash
# Fase 1: traduce Skyward Sword con el traductor de WiiCompiled (la copia de
# Tuna Kart), en un proyecto propio que no toca lo de Mario Kart.
#
#   bash scripts/traducir.sh            # sondeo: lista lo que no sabe traducir
#   ESTRICTO=1 bash scripts/traducir.sh # como irá al final: falla si queda algo
#
# Variables (con sus valores por omisión):
#   JUEGO=SOUP01
#   DISCO=/mnt/c/juegos/SOUP01/DATA      tu disco extraído (sys/ y files/)
#   PRE=/mnt/c/juegos/SOUP01/tuna        salida de rel_prelink.py
#   WS=/mnt/c/tuna-kart/third_party/wiicompiled-tuna
#
# Todo lo generado (Assets/skyward, projects/skyward-*, generated-skyward-*)
# queda dentro de WS y deriva de tu disco: no se sube a GitHub.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
JUEGO="${JUEGO:-SOUP01}"
DISCO="${DISCO:-/mnt/c/juegos/$JUEGO/DATA}"
PRE="${PRE:-/mnt/c/juegos/$JUEGO/tuna}"
WS="${WS:-/mnt/c/tuna-kart/third_party/wiicompiled-tuna}"
CFG="$ROOT/config/$JUEGO"
PID="skyward-$(echo "$JUEGO" | tr 'A-Z' 'a-z')"

[ -d "$WS/translator" ] || { echo "falta $WS (corre scripts/fetch_sources.sh de tuna-kart)"; exit 1; }
[ -f "$CFG/symbols.txt" ] || { echo "falta $CFG (corre tools/ss_puerto_simbolos.py)"; exit 1; }
command -v dotnet >/dev/null || { echo "falta .NET 8 (scripts/setup_wsl.sh de tuna-kart)"; exit 1; }
if [ ! -f "$PRE/main_rels.dol" ]; then
  python3 "$ROOT/tools/rel_prelink.py" --dol "$DISCO/sys/main.dol" --rels "$DISCO/files/rels.arc" \
    --ss-config "$CFG" -o "$PRE"
fi
[ -f "$CFG/ss_hle_$JUEGO.json" ] || python3 "$ROOT/tools/ss_inventario.py" "$CFG" \
  --json "$CFG/ss_hle_$JUEGO.json" --md "$CFG/inventario.md"

SONDEO=--sondeo; [ "${ESTRICTO:-0}" = 1 ] && SONDEO=
python3 "$ROOT/tools/ss_proyecto.py" --prelink "$PRE" --config "$CFG" --ws "$WS" --juego "$JUEGO" $SONDEO

PROJECT="$WS/projects/$PID/recomp.yml"
GEN="$WS/generated-$PID"
dotnet build "$WS/translator/src/Translator.Cli/Translator.Cli.csproj" -c Release -v quiet
DLL="$WS/translator/src/Translator.Cli/bin/Release/net8.0/Translator.Cli.dll"
translator() { (cd "$WS" && dotnet "$DLL" "$@"); }
THREADS=$(nproc); [ "$THREADS" -gt 16 ] && THREADS=16
ENTRY=$(awk '/entry_points:/{f=1;next} f&&/- 0x/{print $2; exit}' "$PROJECT")
mkdir -p "$GEN"
echo "== traduciendo $JUEGO desde $ENTRY ($THREADS hilos); el registro queda en $GEN/traduccion.log"
if [ -n "$SONDEO" ]; then
  # sondeo: con archivos por función, para poder buscar las trampas UNDEFINED(...)
  translator translate-recursive "$ENTRY" --project "$PROJECT" \
    --outdir "$GEN/functions" --output-metadata "$GEN/base_translation_output.json" \
    --prune-stale --threads "$THREADS" 2>&1 | tee "$GEN/traduccion.log"
else
  translator translate-recursive "$ENTRY" --project "$PROJECT" \
    --outdir "$GEN/functions" --output-metadata "$GEN/base_translation_output.json" \
    --production-source-bundle "$GEN/base_translation_sources.bin" \
    --no-function-files --prune-stale --threads "$THREADS" 2>&1 | tee "$GEN/traduccion.log"
fi
translator generate-data-init --project "$PROJECT" 2>&1 | tee -a "$GEN/traduccion.log"

if [ -n "$SONDEO" ]; then
  python3 "$ROOT/tools/ss_informe_traduccion.py" "$GEN/functions" --map "$WS/projects/$PID/MAP.txt" \
    --hle "$CFG/ss_hle_$JUEGO.json" --log "$GEN/traduccion.log" -o "$CFG/traduccion.md"
  echo "== informe completo: config/$JUEGO/traduccion.md"
else
  echo "== estricto: traducido sin instrucciones no soportadas (si hubiera alguna, el traductor habría fallado)"
fi
