#!/usr/bin/env bash
# Fase 3: compila Skyward Sword para la RG35XX H (aarch64, KNULLI) dentro de
# Docker con emulación ARM64, igual que Tuna Kart y Tuna Galaxy 2: Ubuntu 24.04
# (glibc 2.39; KNULLI trae 2.40), clang 18, código para el Cortex-A53.
#
#   bash scripts/compilar_aarch64.sh
#
# Antes, en la PC: scripts/preparar_runtime.sh y scripts/compilar.sh (deja la
# traducción y el manifiesto de compilación; este script no traduce).
# El juego son ~77 000 funciones en C++: emulando ARM, la primera vez tarda
# muchas horas (más que Galaxy 2). Déjalo correr; si se corta, al volver a
# lanzarlo sigue donde iba (la compilación vive en el volumen de Docker
# tuna-skyward-aarch64).
#   JOBS=n          compilaciones a la vez (por omisión, los núcleos)
#   SHARD_JOBS=n    de ellas, cuántas del juego traducido (1 por cada 3 GB de
#                   memoria de Docker): bájalo si Docker se queda sin memoria
#   TUNA_LIMPIAR=1  borra el volumen y empieza de cero
#   TRADUCIDO=O3    el código traducido con -O3 (por omisión -O2, el de WiiCompiled)
#   PGO=generar     binario instrumentado: juega 10-20 min y copia
#                   tunaskyward/skyward-pgo.profraw de la consola a pgo/ de la PC
#   PGO=usar        recompila con ese perfil (PGO_PERFIL=ruta, por omisión
#                   pgo/skyward-pgo.profraw de tuna-skyward)
#   Cada combinación tiene su propio volumen de Docker (la primera vez de cada
#   una recompila todo el juego traducido); la de siempre no se toca.
# Sale: <tuna-kart>/build-skyward-aarch64/tunaskyward (+ sus archivos).
# Después (PowerShell): scripts\desplegar_knulli.ps1
set -euo pipefail
SKYROOT="$(cd "$(dirname "$0")/.." && pwd)"
JUEGO="${JUEGO:-SOUP01}"
WS="${WS:-/mnt/c/tuna-kart/third_party/wiicompiled-tuna}"
WS="$(cd "$WS" && pwd)"
ROOT="$(cd "$WS/../.." && pwd)"
PID="skyward-$(echo "$JUEGO" | tr 'A-Z' 'a-z')"
RT="runtime-$PID"
GEN="generated-$PID"
SALIDA=build-skyward-aarch64
TRADUCIDO="${TRADUCIDO:-O2}"
PGO="${PGO:-no}"
PGO_PERFIL="${PGO_PERFIL:-$SKYROOT/pgo/skyward-pgo.profraw}"
case "$TRADUCIDO" in O2|O3) ;; *) echo "TRADUCIDO debe ser O2 u O3"; exit 1;; esac
case "$PGO" in no|generar|usar) ;; *) echo "PGO debe ser no, generar o usar"; exit 1;; esac
OPC=""        # opciones extra del código traducido (lista de CMake)
LINKX=""      # opciones extra del enlazador
VARIANTE=""
if [ "$TRADUCIDO" = O3 ]; then OPC="-O3"; VARIANTE="-o3"; fi
if [ "$PGO" = generar ]; then
  OPC="${OPC:+$OPC;}-fprofile-generate"; LINKX="-fprofile-generate"; VARIANTE="$VARIANTE-pgo-generar"
elif [ "$PGO" = usar ]; then
  [ -s "$PGO_PERFIL" ] || { echo "falta el perfil $PGO_PERFIL (cópialo de la consola: tunaskyward/skyward-pgo.profraw)"; exit 1; }
  PGO_PERFIL="$(cd "$(dirname "$PGO_PERFIL")" && pwd)/$(basename "$PGO_PERFIL")"
  # El nombre lleva la huella del perfil: un perfil nuevo cambia la opción y recompila.
  PGO_HUELLA="$(sha256sum "$PGO_PERFIL" | cut -c1-12)"
  OPC="${OPC:+$OPC;}-fprofile-use=/build/skyward-$PGO_HUELLA.profdata"; VARIANTE="$VARIANTE-pgo-usar"
fi
command -v docker >/dev/null || { echo "falta Docker (Docker Desktop con integración WSL, como para Tuna Kart)"; exit 1; }
[ -d "$WS/$RT/src" ] || { echo "falta $WS/$RT: corre scripts/preparar_runtime.sh"; exit 1; }
grep -q 'menu relativo Galaxy 2' "$WS/$RT/src/hle/os/tuna_ss_$PID.cpp" && grep -q 'SSEventLocked(ev)' "$WS/$RT/src/hle/input/pad.cpp" \
  || { echo "Falta el mando contextual. Ejecuta scripts/preparar_runtime.sh"; exit 1; }
GXDIR="$WS/$RT/tuna_gx"
[ -f "$GXDIR/CMakeLists.txt" ] && grep -q 'uniform int u_depth_copy;' "$GXDIR/src/gl_renderer.cpp" \
  && grep -q 'TunaSSPrepareScratch' "$GXDIR/src/gl_renderer.cpp" \
  && grep -q 'dst8 | src8' "$GXDIR/src/gl_shadergen.cpp" \
  || { echo "Falta la copia de Tuna GX con Z24 y OR RGB8. Ejecuta scripts/preparar_runtime.sh"; exit 1; }
[ -s "$GXDIR/src/ss_menu.h" ] && grep -q 'ssMenu.begin' "$GXDIR/src/gl_renderer.cpp" \
  && [ -s "$GXDIR/src/ss_copies.h" ] && grep -q 'ss_copies::direct' "$GXDIR/src/gl_renderer.cpp" \
  && grep -q 'ss_render::profile.finish' "$GXDIR/src/gl_renderer.cpp" \
  || { echo "Falta el renderizador H700. Ejecuta scripts/preparar_runtime.sh"; exit 1; }
[ -s "$GXDIR/src/ss_res.h" ] && grep -q 'ss_res::size' "$GXDIR/src/host.cpp" \
  || { echo "Falta la resolución interna (TUNA_SS_RES). Ejecuta scripts/preparar_runtime.sh"; exit 1; }
if [ -n "$OPC" ]; then
  grep -q 'MKW_SS_TRADUCIDO_OPCIONES' "$WS/$RT/cmake/PublicProducts.cmake" \
    || { echo "Falta MKW_SS_TRADUCIDO_OPCIONES (TRADUCIDO/PGO). Ejecuta scripts/preparar_runtime.sh"; exit 1; }
fi
lang=$(grep 'PPC_NATIVE_OVERRIDE_VOID(.*TunaSS_Idioma_' "$WS/$RT/src/hle/os/tuna_ss_$PID.cpp") \
  || { echo "Falta el selector de idioma. Ejecuta scripts/preparar_runtime.sh"; exit 1; }
stamp="$WS/$GEN/build_shards/tuna-idioma.txt"
if ! grep -Fxq "$lang" "$stamp" 2>/dev/null || [ ! -s "$WS/$GEN/build_shards/shards.cmake" ]; then
  echo "== actualizando la traducción y el manifiesto para el selector de idioma"
  JUEGO="$JUEGO" WS="$WS" bash "$SKYROOT/scripts/compilar.sh" --solo-manifiesto
  grep -Fxq "$lang" "$stamp" || { echo "No se confirmó la actualización del idioma"; exit 1; }
fi
[ -f "$WS/$GEN/build_shards/shards.cmake" ] || { echo "falta el manifiesto de compilación: corre scripts/compilar.sh en la PC"; exit 1; }
[ -f "$WS/$GEN/RuntimeConfig.h" ] || { echo "falta $GEN/RuntimeConfig.h: corre scripts/compilar.sh"; exit 1; }
grep -q "$GEN/RuntimeConfig.h" "$WS/$RT/game/runtime_config_values.cpp" \
  || { echo "$RT aún incluye el RuntimeConfig.h de MKW: corre scripts/preparar_runtime.sh"; exit 1; }
grep -q 'ss_tex::finish' "$GXDIR/src/gl_renderer.cpp" && grep -q 'stream().request' "$GXDIR/src/gx_recorder.cpp" &&
  grep -q 'ss_tex::upload' "$GXDIR/src/gl_renderer.cpp" && grep -q 'ssTextures.get' "$GXDIR/src/gx_recorder.cpp" \
  || { echo "Falta el lector de texturas H700. Ejecuta scripts/preparar_runtime.sh"; exit 1; }
echo "== tuna_gx: $GXDIR"

IMG=tuna-kart-build-arm64   # la misma imagen que Tuna Kart y Tuna Galaxy 2
if ! docker image inspect "$IMG" >/dev/null 2>&1; then
  docker run --privileged --rm tonistiigi/binfmt --install arm64 >/dev/null
  docker build --platform linux/arm64 -t "$IMG" - <<'DOCKER'
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    clang-18 lld-18 llvm-18 cmake ninja-build pkg-config git ca-certificates python3 patch file \
    libsdl2-dev libgles-dev libegl-dev && rm -rf /var/lib/apt/lists/*
DOCKER
fi

if [ "$PGO" != no ]; then
  # El perfil necesita la biblioteca de perfiles de clang y llvm-profdata.
  BASE="$IMG"
  IMG=tuna-skyward-pgo-arm64
  if ! docker image inspect "$IMG" >/dev/null 2>&1; then
    docker build --platform linux/arm64 -t "$IMG" - <<DOCKER
FROM $BASE
RUN apt-get update && apt-get install -y --no-install-recommends libclang-rt-18-dev llvm-18 && rm -rf /var/lib/apt/lists/*
DOCKER
  fi
fi

VOL=tuna-skyward-aarch64$VARIANTE
echo "== código traducido: -$TRADUCIDO, PGO $PGO (volumen $VOL)"
if [ "${TUNA_LIMPIAR:-0}" = 1 ]; then docker volume rm -f "$VOL" >/dev/null 2>&1 || true; fi
docker volume create "$VOL" >/dev/null
echo "== compilando Skyward Sword para la RG35XX H; emulando ARM la primera vez tarda muchas horas"
date
# Tuna Kart se monta en la misma ruta que en WSL: el manifiesto de la
# traducción trae rutas absolutas.
PGOMOUNT=()
[ "$PGO" = usar ] && PGOMOUNT=(-v "$PGO_PERFIL:/pgo/skyward-pgo.profraw:ro")
docker run --rm --platform linux/arm64 -v "$ROOT:$ROOT" -v "$VOL:/build" -v "$SKYROOT/tools/ayuda:/ayuda:ro" "${PGOMOUNT[@]}" -w "$WS" \
  -e WS="$WS" -e ROOT="$ROOT" -e RT="$RT" -e GEN="$GEN" -e GXDIR="$GXDIR" -e SALIDA="$SALIDA" \
  -e OPC="$OPC" -e LINKX="$LINKX" -e PGO="$PGO" -e PGO_HUELLA="${PGO_HUELLA:-}" \
  -e JOBS="${JOBS:-}" -e SHARD_JOBS="${SHARD_JOBS:-}" "$IMG" bash -c '
  set -eo pipefail
  J=${JOBS:-$(nproc)}
  MEM_GB=$(awk "/MemTotal/ {print int(\$2/1048576)}" /proc/meminfo)
  SJ=${SHARD_JOBS:-$(( MEM_GB / 3 ))}
  [ "$SJ" -ge 1 ] || SJ=1
  echo "núcleos $(nproc), memoria ${MEM_GB} GB: $J compilaciones a la vez, $SJ del juego traducido"
  if [ "$PGO" = usar ]; then
    P=/build/skyward-$PGO_HUELLA.profdata
    [ -s "$P" ] || llvm-profdata-18 merge -o "$P" /pgo/skyward-pgo.profraw
    echo "perfil PGO: $P ($(du -h "$P" | cut -f1))"
  fi
  cmake -G Ninja -S "$WS/$RT" -B /build -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_C_COMPILER=clang-18 -DCMAKE_CXX_COMPILER=clang++-18 \
        -DCMAKE_EXE_LINKER_FLAGS="-fuse-ld=lld-18${LINKX:+ $LINKX}" -DCMAKE_SHARED_LINKER_FLAGS=-fuse-ld=lld-18 \
        -DMKW_SS_TRADUCIDO_OPCIONES="$OPC" \
        -DMKW_TUNA_GX=ON -DMKW_BUILD_PRODUCTS=ON -DMKW_AARCH64_CPU=cortex-a53 \
        -DTUNA_GX_DIR="$GXDIR" \
        -DMKW_ENABLE_OPENXR=OFF -DMKW_ENABLE_VOICECHAT=OFF -DMKW_TRANSLATED_COMPILE_JOBS=$SJ \
        -DMKW_GENERATED_DIR="$WS/$GEN" -DMKW_TRANSLATED_SHARD_MANIFEST="$WS/$GEN/build_shards/shards.cmake" \
        | tail -5
  set +e
  cmake --build /build --target WiiCompiled -j"$J" > /build/build.log 2>&1
  rc=$?
  set -e
  O="$ROOT/$SALIDA"
  mkdir -p "$O"
  cp /build/build.log "$O/build.log"
  if [ $rc -ne 0 ]; then
    echo "== falló la compilación; primeros errores (todo en $SALIDA/build.log):"
    grep -m 15 -E "error:|undefined reference|FAILED" /build/build.log || tail -20 /build/build.log
    exit $rc
  fi
  BIN=$(find /build -maxdepth 2 -type f -name WiiCompiled -print -quit)
  [ -s "$BIN" ] || { echo "La compilación no produjo WiiCompiled"; exit 1; }
  D=$(dirname "$BIN")
  mkdir -p "$O/ayuda-mpls"
  clang-18 -std=c11 -Os -mcpu=cortex-a53 /ayuda/visor.c -o "$O/ayuda-mpls/visor" -ldl
  cp "$BIN" "$O/tunaskyward"   # con símbolos: los informes de cierre los usan
  for f in dsp_coef.bin cacert.pem; do [ -f "$D/$f" ] && cp "$D/$f" "$O/"; done
  [ -d "$D/wii_bootstrap" ] && rm -rf "$O/wii_bootstrap" && cp -r "$D/wii_bootstrap" "$O/"
  file "$O/tunaskyward" 2>/dev/null || true
  echo "listo: $SALIDA/tunaskyward ($(du -h "$O/tunaskyward" | cut -f1)), código traducido ${OPC:-sin opciones extra}"
  if [ "$PGO" = generar ]; then
    echo "binario INSTRUMENTADO (más lento): juega 10-20 min variados y trae tunaskyward/skyward-pgo.profraw a pgo/ de la PC"
  fi
'
python3 "$SKYROOT/tools/ayuda/paginas.py" "$ROOT/$SALIDA/ayuda-mpls"
date
echo "para copiarlo a la consola (PowerShell, desde C:\\tuna-skyward): powershell -ExecutionPolicy Bypass -File scripts\\desplegar_knulli.ps1"
