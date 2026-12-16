#!/usr/bin/env bash
# Fase 2: compila Skyward Sword recompilado para la PC (WSL, x86), para la
# primera prueba de arranque. No es la versión de la consola.
#
#   bash scripts/compilar.sh                 # traduce (estricto) y compila
#   bash scripts/compilar.sh --solo-manifiesto  # actualiza la traducción para ARM64 sin compilar para x86
#   bash scripts/compilar.sh --sin-traducir  # usa la traducción que ya hay
#
# Antes: scripts/preparar_runtime.sh. Sale: <tuna-kart>/build-skyward-x86_64/WiiCompiled.
# La primera vez son ~77 000 funciones de C++: tarda mucho; las siguientes,
# solo lo que cambie. Variables: JUEGO, WS, BUILD_DIR, JOBS.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
JUEGO="${JUEGO:-SOUP01}"
WS="${WS:-/mnt/c/tuna-kart/third_party/wiicompiled-tuna}"
WS="$(cd "$WS" && pwd)"
PID="skyward-$(echo "$JUEGO" | tr 'A-Z' 'a-z')"
RT="runtime-$PID"
GEN="$WS/generated-$PID"
PROJECT="$WS/projects/$PID/recomp.yml"
BUILD="${BUILD_DIR:-$(cd "$WS/../.." && pwd)/build-skyward-$(uname -m)}"
JOBS="${JOBS:-$(nproc)}"
[ -d "$WS/$RT/src" ] || { echo "falta $WS/$RT: corre scripts/preparar_runtime.sh"; exit 1; }
GXDIR="$WS/$RT/tuna_gx"
[ -f "$GXDIR/CMakeLists.txt" ] && grep -q 'uniform int u_depth_copy;' "$GXDIR/src/gl_renderer.cpp" \
  && grep -q 'TunaSSPrepareScratch' "$GXDIR/src/gl_renderer.cpp" \
  && grep -q 'dst8 | src8' "$GXDIR/src/gl_shadergen.cpp" \
  || { echo "Falta la copia de Tuna GX con Z24 y OR RGB8. Ejecuta scripts/preparar_runtime.sh"; exit 1; }
if [ "${1:-}" != "--sin-traducir" ]; then
  JUEGO="$JUEGO" WS="$WS" ESTRICTO=1 bash "$ROOT/scripts/traducir.sh"
fi
grep -q "$RT/src" "$PROJECT" || { echo "$PROJECT no apunta a $RT: corre traducir.sh"; exit 1; }
[ -f "$GEN/base_translation_output.json" ] || { echo "falta la traducción: corre sin --sin-traducir"; exit 1; }
[ -f "$GEN/RuntimeConfig.h" ] || { echo "falta $GEN/RuntimeConfig.h"; exit 1; }
grep -q "generated-$PID/RuntimeConfig.h" "$WS/$RT/game/runtime_config_values.cpp" \
  || { echo "$RT aún incluye el RuntimeConfig.h de MKW: corre preparar_runtime.sh"; exit 1; }
echo "== r13/r2: $(grep -o 'SDA[12]_BASE = 0x[0-9A-Fa-f]*' "$GEN/RuntimeConfig.h" | tr '\n' ' ')"
DLL="$WS/translator/src/Translator.Cli/bin/Release/net8.0/Translator.Cli.dll"
[ -f "$DLL" ] || dotnet build "$WS/translator/src/Translator.Cli/Translator.Cli.csproj" -c Release -v quiet
echo "== manifiesto de compilación"
(cd "$WS" && dotnet "$DLL" emit-build-shards --project "$PROJECT" \
   --base-metadata "$GEN/base_translation_output.json" --base-functions-dir "$GEN/functions" \
   --native-source-dir "$RT/src" --out "$GEN/build_shards" | tail -3)
if [ "${1:-}" != "--sin-traducir" ]; then
  grep 'PPC_NATIVE_OVERRIDE_VOID(.*TunaSS_Idioma_' "$WS/$RT/src/hle/os/tuna_ss_$PID.cpp" > "$GEN/build_shards/tuna-idioma.txt"
fi
if [ "${1:-}" = "--solo-manifiesto" ]; then
  echo "== manifiesto e idioma listos para ARM64"
  exit 0
fi
echo "== cmake ($JOBS a la vez) -> $BUILD"
mkdir -p "$BUILD"
cmake -S "$WS/$RT" -B "$BUILD" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ \
  -DMKW_TUNA_GX=ON -DMKW_BUILD_PRODUCTS=ON -DMKW_X86_CPU_PROFILE=v2 \
  -DMKW_ENABLE_OPENXR=OFF -DMKW_ENABLE_VOICECHAT=OFF \
  -DMKW_GENERATED_DIR="$GEN" -DMKW_TRANSLATED_SHARD_MANIFEST="$GEN/build_shards/shards.cmake" \
  2>&1 | tee "$BUILD/cmake.log" | tail -5
set +e
cmake --build "$BUILD" --target WiiCompiled -j "$JOBS" > "$BUILD/build.log" 2>&1
rc=$?
set -e
if [ $rc -ne 0 ]; then
  echo "== falló la compilación; primeros errores (todo en $BUILD/build.log):"
  grep -m 15 -E "error:|undefined reference|FAILED" "$BUILD/build.log" || tail -20 "$BUILD/build.log"
  exit $rc
fi
BIN=$(find "$BUILD" -maxdepth 2 -type f -name WiiCompiled -print -quit)
[ -s "$BIN" ] || { echo "La compilación no produjo WiiCompiled"; exit 1; }
echo "== listo: $BIN"
echo "   para probar: bash scripts/arrancar.sh"
