#!/usr/bin/env bash
# Paso 5. Al instalar se conserva el perfil completo del H700.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
case "${1:-iniciar}" in
    iniciar|enviar|compilar|medir|normal|restaurar) ;;
    *) echo 'Opciones de sincronía: iniciar, enviar, compilar, medir, normal, restaurar' >&2; exit 2 ;;
esac
exec bash "$root/scripts/mrt_h700.sh" sinc "$@"
