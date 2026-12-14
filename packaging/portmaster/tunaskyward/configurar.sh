#!/usr/bin/env bash
# Compartido entre el lanzador de KNULLI y la prueba de WSL.
set -euo pipefail
dir=$1
data=$2
mkdir -p "$dir/UserData"
touch "$dir/portable.txt"
conf="$dir/UserData/Config.toml"
tmp=$(mktemp "$conf.XXXXXX")
trap 'rm -f "$tmp"' EXIT
source_file="$conf"
if [ ! -s "$conf" ]; then
  source_file="$(dirname "$0")/Config.plantilla.toml"
fi
# Pasar la ruta por ENVIRON evita que awk interprete sus barras o ampersands.
data=${data//\\/\\\\}
data=${data//\"/\\\"}
DVD_ROOT="$data" awk '
  function emit() {
    print "dvd_root = \"" ENVIRON["DVD_ROOT"] "\""
    written = 1
  }
  /^[[:space:]]*\[/ {
    if (paths && !written) emit()
    paths = ($0 ~ /^[[:space:]]*\[paths\][[:space:]]*(#.*)?$/)
    if (paths) found = 1
  }
  paths && /^[[:space:]]*dvd_root[[:space:]]*=/ {
    if (!written) emit()
    next
  }
  { print }
  END {
    if (!found) print "\n[paths]"
    if (!written) emit()
  }
' "$source_file" > "$tmp"
[ -s "$tmp" ]
if ! cmp -s "$conf" "$tmp"; then mv -f "$tmp" "$conf"; fi
