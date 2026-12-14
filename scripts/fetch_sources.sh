#!/usr/bin/env bash
# Descarga solo lo que hace falta de dos decomps (CC0), fijados a un commit:
#   third_party/ss   zeldaret/ss    config/SOUE01  (símbolos de Skyward Sword)
#   third_party/mkw  doldecomp/mkw  config/RMCP01  (símbolos de Mario Kart Wii PAL,
#                    para saber qué es cada sustitución nativa del runtime)
# No trae nada de Nintendo.
#
# Sparse checkout: los repos completos no caben bien en C:\ (NTFS no distingue
# mayúsculas y rechaza algunos nombres), y aquí no hacen falta.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

fetch() {  # nombre url commit carpeta mínimo_de_symbols.txt
  local dir="$ROOT/third_party/$1"
  if [ -L "$dir" ] || { [ -d "$dir" ] && [ ! -f "$dir/.tuna-sparse" ] && [ -n "$(ls -A "$dir")" ]; }; then
    echo "$dir ya existe y no está gestionado por este script. Se conserva intacto." >&2
    exit 1
  fi
  mkdir -p "$dir"
  (
    cd "$dir"
    if [ ! -d .git ]; then
      git init -q
      git remote add origin "$2"
      git config core.autocrlf false
      git sparse-checkout init --no-cone
      printf '/%s/\n' "$4" > .git/info/sparse-checkout
      touch .tuna-sparse
    fi
    git fetch -q --depth 1 origin "$3"
    git checkout -q --detach FETCH_HEAD
    n=$(find "$4" -name symbols.txt | wc -l)
    echo "$1 en $(git rev-parse --short HEAD): $4 con $n symbols.txt (mínimo $5)"
    [ "$n" -ge "$5" ]
  )
}

fetch ss  https://github.com/zeldaret/ss    96f2dd5497c4ceb595de76fd897fbb1542b27323 config/SOUE01 637
fetch mkw https://github.com/doldecomp/mkw  8b9b5ee653da28663e498039e52f5d19f929a011 config/RMCP01 1
