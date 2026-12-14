#!/usr/bin/env bash
# Con Mesa en WSL/Linux: probar el shader real sobre píxeles de profundidad conocidos.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WS="${WS:-/mnt/c/tuna-kart/third_party/wiicompiled-tuna}"
GX="${1:-$WS/runtime-skyward-soup01/tuna_gx}"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
renderer="$GX/src/gl_renderer.cpp"
grep -q 'uniform int u_depth_copy;' "$renderer" || { echo "Falta el parche Z24. Ejecuta preparar_runtime.sh"; exit 1; }
sed -n '/static const char\* kCopyVs =/,/^)";/p; /static const char\* kCopyFs =/,/^)";/p' "$renderer" > "$tmp/shader.inc"
"${CXX:-c++}" -std=c++20 -I"$tmp" "$ROOT/tests/gles_depth.cpp" -l:libEGL.so.1 -l:libGLESv2.so.2 -o "$tmp/test"
EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/test"
