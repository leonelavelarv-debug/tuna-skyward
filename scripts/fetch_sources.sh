#!/usr/bin/env bash
# Descarga el decomp de Skyward Sword (zeldaret/ss, CC0) en third_party/ss,
# fijado al commit con el que se midió docs/informes/ss_inventario.md.
# Solo se usan sus config/SOUE01 (símbolos y splits): no trae nada de Nintendo.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SS_COMMIT=96f2dd5497c4ceb595de76fd897fbb1542b27323
mkdir -p "$ROOT/third_party"
cd "$ROOT/third_party"
if [ ! -d ss/.git ]; then
  git init -q ss
  git -C ss remote add origin https://github.com/zeldaret/ss
fi
git -C ss fetch -q --depth 1 origin "$SS_COMMIT"
git -C ss checkout -q FETCH_HEAD
echo "zeldaret/ss en $(git -C ss rev-parse --short HEAD): third_party/ss/config/SOUE01"
