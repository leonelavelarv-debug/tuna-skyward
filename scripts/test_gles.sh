#!/usr/bin/env bash
# Con Mesa en WSL/Linux: probar el shader real sobre píxeles de profundidad conocidos.
set -euo pipefail
export TUNA_SS_FLUJO=0 TUNA_SS_CS=0 TUNA_SS_COLA=0 TUNA_SS_MRT=0 TUNA_SS_FILA=0 TUNA_SS_FETCH=0 TUNA_SS_POSTFX=0 TUNA_SS_PRESENTA=0 TUNA_SS_POST=0 TUNA_SS_REGISTRO=0
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WS="${WS:-/mnt/c/tuna-kart/third_party/wiicompiled-tuna}"
GX="${1:-$WS/runtime-skyward-soup01/tuna_gx}"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
renderer="$GX/src/gl_renderer.cpp"
grep -q 'uniform int u_depth_copy;' "$renderer" || { echo "Falta el parche Z24. Ejecuta preparar_runtime.sh"; exit 1; }
grep -q 'dst8 | src8' "$GX/src/gl_shadergen.cpp" || { echo "Falta OR RGB8. Ejecuta preparar_runtime.sh"; exit 1; }
sed -n '/static const char\* kCopyVs =/,/^)";/p; /static const char\* kCopyFs =/,/^)";/p' "$renderer" > "$tmp/shader.inc"
"${CXX:-c++}" -std=c++20 -I"$tmp" -I"$GX/src" "$ROOT/tests/gles_depth.cpp" "$GX/src/gl_shadergen.cpp" -l:libEGL.so.1 -l:libGLESv2.so.2 -o "$tmp/test"
TUNA_DEBUG=0 PETARI_GLVIS= EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/test"

TUNA_SS_REGISTRO=2 TUNA_DEBUG=0 PETARI_GLVIS= EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/test"

# Enlazar únicamente las rutinas de EFB del renderer generado.
"${CXX:-c++}" -std=c++20 -pthread -O1 -DTARGET_PC=1 -DTUNA_KNULLI=1 -ffunction-sections -fdata-sections \
  -I"$GX/include" -I"$GX/src" "$ROOT/tests/gles_efb.cpp" "$GX/src/gl_shadergen.cpp" "$GX/src/tex_decode.cpp" -Wl,--gc-sections \
  -l:libEGL.so.1 -l:libGLESv2.so.2 -o "$tmp/efb"
for copies in 0 1 2 3 4 5 6 7; do
    mode=$((copies%4))
    TUNA_DEBUG=0 TUNA_SS_POST=0 TUNA_SS_TILES=0 TUNA_SS_MENU="$mode" TUNA_SS_LOTES="$copies" TUNA_SS_COPIAS="$copies" TUNA_SS_RENDER="$((mode==0 ? 0 : 7))" TUNA_SS_EFB="$mode" EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/efb"
done
# Repetir la prueba con la configuración recomendada en la RG35XX H.
TUNA_DEBUG=0 TUNA_SS_TILES=0 TUNA_SS_MENU=3 TUNA_SS_LOTES=0 TUNA_SS_COPIAS=7 TUNA_SS_RENDER=7 TUNA_SS_EFB=3 \
  EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/efb"

# Reutilizar solo superficies comprobadas, en el camino de shader y el de blit.
for lotes in 0 7; do
    TUNA_DEBUG=0 TUNA_SS_POST=2 TUNA_SS_PARES=0 TUNA_SS_MULTIREC=1 TUNA_SS_TILES=1 TUNA_SS_MENU=3 TUNA_SS_LOTES="$lotes" TUNA_SS_COPIAS=7 TUNA_SS_RENDER=7 TUNA_SS_EFB=3 \
      EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/efb"
done

# Fila de 32 × 32, fija y alternada, por shader y blit.
for fila in 1 2; do
    for lotes in 0 7; do
        TUNA_DEBUG=0 TUNA_SS_FILA="$fila" TUNA_SS_POST=0 TUNA_SS_PARES=0 TUNA_SS_MULTIREC=1 TUNA_SS_TILES=1 TUNA_SS_MENU=3 TUNA_SS_LOTES="$lotes" TUNA_SS_COPIAS=7 TUNA_SS_RENDER=7 TUNA_SS_EFB=3 \
          EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/efb"
    done
done

# Control con la caché de un registro aunque TILES esté activo.
TUNA_DEBUG=0 TUNA_SS_PARES=0 TUNA_SS_MULTIREC=0 TUNA_SS_TILES=1 TUNA_SS_MENU=3 TUNA_SS_LOTES=0 TUNA_SS_COPIAS=7 TUNA_SS_RENDER=7 TUNA_SS_EFB=3 \
  EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/efb"

# Repetición de la región de x=64, con el camino normal y con blit.
for lotes in 0 7; do
    TUNA_DEBUG=0 TUNA_SS_POST=1 TUNA_SS_PARES=1 TUNA_SS_MULTIREC=1 TUNA_SS_TILES=1 TUNA_SS_MENU=3 TUNA_SS_LOTES="$lotes" TUNA_SS_COPIAS=7 TUNA_SS_RENDER=7 TUNA_SS_EFB=3 \
      EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/efb"
done

# Conversión RGB8/RGBA6 con validación del controlador y control sin EFB 1.
for prueba in 1:3 2:3 2:0; do
    TUNA_DEBUG=0 TUNA_SS_FETCH="${prueba%:*}" TUNA_SS_EFB="${prueba#*:}" TUNA_SS_FILA=1 \
      TUNA_SS_TILES=1 TUNA_SS_MENU=3 TUNA_SS_LOTES=0 TUNA_SS_POST=0 TUNA_SS_PARES=0 \
      TUNA_SS_COPIAS=7 TUNA_SS_RENDER=7 EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/efb"
done

# En Mesa se puede ocultar la variante coherente para verificar el retorno
# automático aunque siga disponible EXT_shader_framebuffer_fetch_non_coherent.
if [[ ${SS_TEST_MESA_FALLBACK:-0} = 1 ]]; then
    env -u SS_REQUIRE_FETCH SS_REQUIRE_FALLBACK=1 MESA_EXTENSION_OVERRIDE=-GL_EXT_shader_framebuffer_fetch \
      TUNA_DEBUG=0 TUNA_SS_FETCH=2 TUNA_SS_EFB=3 TUNA_SS_FILA=1 TUNA_SS_PARES=0 \
      TUNA_SS_TILES=1 TUNA_SS_MENU=3 TUNA_SS_LOTES=0 TUNA_SS_POST=0 TUNA_SS_COPIAS=7 \
      TUNA_SS_RENDER=7 EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/efb"
fi

# Copias de posprocesado sin cambiar de framebuffer, con y sin FETCH.
for fetch in 0 1; do
    TUNA_SS_CS=2 TUNA_SS_COLA=1 TUNA_SS_FETCH="$fetch" TUNA_DEBUG=0 TUNA_SS_TILES=1 \
      TUNA_SS_MENU=3 TUNA_SS_LOTES=0 TUNA_SS_COPIAS=7 TUNA_SS_RENDER=7 TUNA_SS_EFB=3 \
      TUNA_SS_FILA=1 EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/efb"
done

# Paso 4 con el perfil estable, sin cambiar el entorno del resto de pruebas.
for flow in 4 5 6 7 8 9 10 11; do
TUNA_SS_FLUJO="$flow" TUNA_SS_PRESENTA=1 TUNA_SS_VBO=1 TUNA_SS_FILA=1 TUNA_SS_TILES=1 \
  TUNA_SS_GXHILO=1 TUNA_SS_FRENO=1 TUNA_SS_RES=100 TUNA_SS_FETCH=1 TUNA_SS_LOTES=0 \
  TUNA_SS_Z2=0 TUNA_SS_MENU=3 TUNA_SS_COPIAS=7 TUNA_SS_RENDER=7 TUNA_SS_EFB=3 TUNA_DEBUG=0 \
  EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/efb"
done

if [[ ${SS_TEST_MESA_FALLBACK:-0} = 1 ]]; then
    env -u SS_REQUIRE_FETCH -u SS_REQUIRE_DIRECT SS_REQUIRE_FALLBACK=1 \
      MESA_EXTENSION_OVERRIDE=-GL_EXT_shader_framebuffer_fetch TUNA_SS_FLUJO=8 \
      TUNA_SS_PRESENTA=1 TUNA_SS_VBO=1 TUNA_SS_FILA=1 TUNA_SS_TILES=1 TUNA_SS_GXHILO=1 \
      TUNA_SS_FRENO=1 TUNA_SS_RES=100 TUNA_SS_FETCH=1 TUNA_SS_LOTES=0 TUNA_SS_MENU=3 \
      TUNA_SS_COPIAS=7 TUNA_SS_RENDER=7 TUNA_SS_EFB=3 TUNA_DEBUG=0 \
      EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/efb"
fi

# Comparar los triángulos y el estado de los vértices con el camino original.
"${CXX:-c++}" -std=c++20 -pthread -O1 -DTARGET_PC=1 -DTUNA_KNULLI=1 -ffunction-sections -fdata-sections \
  -I"$GX/include" -I"$GX/src" "$ROOT/tests/gx_mallas.cpp" "$GX/src/tex_decode.cpp" \
  "$GX/src/gl_shadergen.cpp" -Wl,--gc-sections -l:libEGL.so.1 -l:libGLESv2.so.2 -o "$tmp/mallas"
env -u PETARI_DLCHECK -u PETARI_NODLCACHE -u PETARI_GLITEMS TUNA_SS_MALLAS=1 TUNA_SS_REGISTRO=2 TUNA_DEBUG=0 "$tmp/mallas"

# El lector no usa GL. Al preparar, comprobar las dos rutas de subida.
"${CXX:-c++}" -std=c++20 -O1 -pthread -I"$GX/src" -I"$ROOT/tunacook" \
  "$ROOT/tests/gx_stream.cpp" "$GX/src/tex_decode.cpp" -l:libEGL.so.1 -l:libGLESv2.so.2 -o "$tmp/stream"
env -u PETARI_DUMP TUNA_SS_ASYNC=1 TUNA_SS_TEXTURAS=1 EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" \
  "$tmp/stream" "$tmp/fixture"
