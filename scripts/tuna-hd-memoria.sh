#!/bin/sh
# Solo lectura. Ejecutar en Linux con Tuna Skyward abierto, sin paquete HD.
# sh tuna-hd-memoria.sh [segundos de muestreo] [PID alternativo]
# Sin PID usa pidof. No requiere paquetes ni modifica el sistema.
set -eu
export LC_ALL=C
seconds=${1:-300}
pid=${2:-}
case "$seconds" in ''|0|*[!0-9]*) echo 'Duración no válida' >&2; exit 2;; esac
if [ -z "$pid" ]; then
    set -- $(pidof tunaskyward 2>/dev/null || true)
    if [ "$#" -ne 1 ]; then
        echo 'Abre una sola partida de Tuna Skyward antes de ejecutar el medidor.' >&2
        exit 1
    fi
    pid=$1
fi
case "$pid" in ''|0|*[!0-9]*) echo 'PID no válido' >&2; exit 2;; esac
status=/proc/$pid/status
[ -r "$status" ] || { echo 'No se puede leer el proceso.' >&2; exit 1; }
# Con cgroup v2 tomar también el menor margen de las cuotas duras visibles.
cg=$(awk -F: '$1=="0" {print $3; exit}' "/proc/$pid/cgroup" 2>/dev/null || true)
set -- /proc/meminfo "$status" /proc/vmstat
case "$cg" in
    *..*) cg= ;;
    /*) d=/sys/fs/cgroup${cg%/}
        while [ "$d" != /sys/fs/cgroup ] && [ -d "$d" ]; do
            if [ -r "$d/memory.max" ] && [ -r "$d/memory.current" ]; then
                set -- "$@" "$d/memory.max" "$d/memory.current"
            fi
            d=${d%/*}
        done ;;
esac
printf '%s\n' 'sample,MemTotal_KiB,MemAvailable_KiB,VmRSS_KiB,VmHWM_KiB,VmSwap_KiB,pswpin,pswpout,headroom_KiB'
i=0
low=0
first=0
active=0
while [ "$i" -lt "$seconds" ] && [ -r "$status" ]; do
    row=$(awk -v n="$i" '
        $1=="MemTotal:" {t=$2}
        $1=="MemAvailable:" {a=$2; found=1}
        $1=="VmRSS:" {rss=$2; live=1}
        $1=="VmHWM:" {hwm=$2}
        $1=="VmSwap:" {sw=$2}
        $1=="pswpin" {pi=$2}
        $1=="pswpout" {po=$2}
        FILENAME ~ /memory.max$/ {lim=$1}
        FILENAME ~ /memory.current$/ && lim ~ /^[0-9]+$/ {
            f=int((lim-$1)/1024); if(f<0) f=0
            if (!bounded || f<freecg) freecg=f
            bounded=1
        }
        END {
            if(!found || !live || t<=0) exit 1
            available=(bounded && freecg<a)?freecg:a
            printf "%d,%.0f,%.0f,%.0f,%.0f,%.0f,%.0f,%.0f,%.0f",n,t,a,rss,hwm,sw,pi,po,available
        }' "$@") || { if [ -r "$status" ]; then echo 'Muestra incompleta. Descarta la medición.' >&2; exit 1; fi; break; }
    printf '%s\n' "$row"
    value=${row##*,}
    if [ "$i" -eq 0 ] || [ "$value" -lt "$low" ]; then low=$value; fi
    tmp=${row%,*}
    out=${tmp##*,}
    tmp=${tmp%,*}
    inpages=${tmp##*,}
    if [ "$i" -eq 0 ]; then first=$inpages/$out; fi
    if [ "$inpages/$out" != "$first" ]; then active=1; fi
    i=$((i+1))
    if [ "$i" -lt "$seconds" ]; then sleep 1; fi
done
[ "$i" -gt 0 ] || exit 1
awk -v k="$low" -v n="$i" -v sw="$active" 'BEGIN{
    cap=int((k/1024-144)/1.25)
    if(cap>24) cap=24
    if(cap<8 || sw || n<120) cap=0
    printf "Muestras %.0f | margen mínimo %.1f MiB | tope HD provisional %d MiB\n",n,k/1024,cap
    if(sw) print "Hubo actividad de swap en el sistema. Repite la prueba sin presión de memoria."
    if(n<120) print "Muestra corta. Repite durante al menos dos minutos."
}' >&2
