#!/usr/bin/env bash
# Paso 9. Control y datos compactos de GPU en el mismo ejecutable.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
case "${1:-iniciar}" in
    iniciar|enviar|compilar|medir|normal|restaurar) ;;
    *) echo 'Usa iniciar, enviar, compilar, medir, normal o restaurar.' >&2; exit 2 ;;
esac
exec bash "$root/scripts/mrt_h700.sh" datos "$@"
