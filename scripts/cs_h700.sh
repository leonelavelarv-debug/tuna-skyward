#!/usr/bin/env bash
# Compilación incremental, prueba CS y recuperación desde WSL.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
case "${1:-iniciar}" in
    iniciar|enviar|compilar|medir|normal|restaurar) ;;
    *) echo "Uso: bash scripts/cs_h700.sh iniciar|compilar|enviar|medir|normal|restaurar [KNULLI|IPv4] [respaldo]" >&2; exit 2 ;;
esac
exec bash "$root/scripts/mrt_h700.sh" cs "$@"
