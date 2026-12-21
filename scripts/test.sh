#!/usr/bin/env bash
# Pruebas sin datos de Nintendo. Con third_party/ss también regenera el inventario.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
python3 skyward.py --help > /dev/null
echo "OK   skyward.py arranca"
python3 -m unittest discover -s tests
(
  set -e
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  "${CXX:-c++}" -std=c++17 -pthread -Itools/runtime tests/present_host.cpp -o "$tmp/present"
  "$tmp/present"
  echo "OK   presentación, límites de espera e intervalos"
  "${CXX:-c++}" -std=c++17 -Wall -Werror -Itools/runtime tests/res_host.cpp -o "$tmp/res"
  "$tmp/res"
  echo "OK   resolución interna del EFB (TUNA_SS_RES)"
  "${CXX:-c++}" -std=c++17 -O1 -Wall -Werror -pthread -Itools/runtime tests/gxhilo_host.cpp -o "$tmp/gxhilo"
  "$tmp/gxhilo" >/dev/null
  echo "OK   GX en su propio hilo (TUNA_SS_GXHILO): anillo, saltos, sync y cuadros"
)
if [ -d third_party/ss/config/SOUE01 ]; then
  python3 tools/ss_inventario.py third_party/ss/config/SOUE01 --md /tmp/ss_inventario.md
  diff -q /tmp/ss_inventario.md docs/informes/ss_inventario.md > /dev/null \
    && echo "OK   inventario igual al de docs/informes" \
    || echo "AVISO: el inventario cambió (¿otro commit del decomp?): /tmp/ss_inventario.md"
fi
echo "todo bien"
