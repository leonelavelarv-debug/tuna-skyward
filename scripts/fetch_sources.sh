#!/usr/bin/env bash
# Descarga del decomp de Skyward Sword (zeldaret/ss, CC0) SOLO config/SOUE01
# (símbolos y splits) en third_party/ss, fijado al commit con el que se midió
# docs/informes/ss_inventario.md. No trae nada de Nintendo.
#
# Sparse checkout: el repo completo no cabe bien en C:\ (NTFS no distingue
# mayúsculas y rechaza algunos nombres), y aquí no hace falta.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SS_COMMIT=96f2dd5497c4ceb595de76fd897fbb1542b27323
SS="$ROOT/third_party/ss"
if [ -d "$SS" ] && [ ! -f "$SS/.tuna-sparse" ]; then
  echo "borrando un third_party/ss a medias de una descarga anterior"
  rm -rf "$SS"
fi
mkdir -p "$SS"
cd "$SS"
if [ ! -d .git ]; then
  git init -q
  git remote add origin https://github.com/zeldaret/ss
  git config core.autocrlf false
  git sparse-checkout init --no-cone
  printf '/config/SOUE01/\n' > .git/info/sparse-checkout
  touch .tuna-sparse
fi
git fetch -q --depth 1 origin "$SS_COMMIT"
git checkout -q -f FETCH_HEAD
n=$(find config/SOUE01 -name symbols.txt | wc -l)
echo "zeldaret/ss en $(git rev-parse --short HEAD): config/SOUE01 con $n symbols.txt (debe ser 637)"
[ "$n" -eq 637 ]
