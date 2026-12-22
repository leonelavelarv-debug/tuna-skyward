#!/usr/bin/env bash
# WSL, KNULLI y una instalación SOUP01 existente. El juego se inicia desde Ports.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
profile=mrt
if [[ ${1:-} == cs ]]; then profile=cs; shift; fi
action=${1:-iniciar}
ip=${2:-KNULLI}
export WS=${WS:-/mnt/c/tuna-kart/third_party/wiicompiled-tuna}
usage() {
    echo 'Uso: bash scripts/mrt_h700.sh iniciar|compilar|enviar|z2|medir|restaurar [KNULLI|IPv4] [respaldo]' >&2
    exit 2
}
case "$action" in
    iniciar|enviar|compilar|medir) (( $#<=2 )) || usage ;;
    z2) [[ $profile == mrt && $# -le 2 ]] || usage ;;
    normal) [[ $profile == cs && $# -le 2 ]] || usage ;;
    restaurar) [[ $# == 3 && $3 =~ ^[.]mrt-[A-Za-z0-9]{6}$ ]] || usage ;;
    *) usage ;;
esac
[[ $ip == KNULLI || $ip =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || usage
if [[ $action == iniciar || $action == compilar ]]; then
    command -v docker >/dev/null && docker info >/dev/null ||
        { echo 'Enciende Docker Desktop con integración WSL.' >&2; exit 1; }
    export JUEGO=SOUP01 TUNA_LIMPIAR=0
    python3 tools/runtime/actualizar_mrt.py "$WS"
    gx="$WS/runtime-skyward-soup01/tuna_gx/src"
    grep -q 'ss-mrt-inicio' "$gx/gl_renderer.cpp" && grep -q '\[ss-mrt\]' "$gx/host.cpp" &&
        grep -q 'ssDraw.take' "$gx/host.cpp" ||
        { echo 'No se aplicaron los parches MRT al runtime privado.' >&2; exit 1; }
    if [[ $profile == cs ]]; then
        grep -q 'ss-cs-inicio' "$gx/gl_renderer.cpp" && grep -q 'ss_cs::trial.report()' "$gx/host.cpp" ||
            { echo 'Falta la integración CS en la copia privada.' >&2; exit 1; }
    fi
    bash scripts/compilar_aarch64.sh
    if [[ $action == compilar ]]; then exit 0; fi
    action=enviar
fi
connect_console() {
    echo "KNULLI en $ip. Introduce la contraseña de root cuando la pida SSH." >&2
    ssh -T -o ConnectTimeout=10 -o ServerAliveInterval=15 -o BatchMode=no \
        -o ControlPath=none -o PubkeyAuthentication=no -o PasswordAuthentication=yes \
        -o KbdInteractiveAuthentication=yes -o PreferredAuthentications=password,keyboard-interactive \
        "root@$ip" "$@"
}
if [[ $action == medir ]]; then
    log=$(mktemp "${TMPDIR:-/tmp}/tuna-mrt.XXXXXX")
    connect_console 'cat /userdata/roms/ports/tunaskyward/launcher.log' > "$log"
    echo "Registro local guardado en $log"
    if [[ $profile == cs ]]; then
        python3 tools/analizar_mrt.py "$log" --cs
    else
        python3 tools/analizar_mrt.py "$log"
    fi
    exit 0
fi
file=/dev/null
hash=none
if [[ $action == enviar ]]; then
    file="$(cd "$WS/../.." && pwd)/build-skyward-aarch64/tunaskyward"
    [[ -s $file ]] && grep -aq 'ss-mrt-inicio' "$file" && grep -aq '\[ss-mrt\]' "$file" ||
        { echo "Falta la compilación MRT en $file" >&2; exit 1; }
    if [[ $profile == cs ]]; then
        grep -aq 'ss-cs-inicio' "$file" && grep -aq '\[ss-cs\]' "$file" && grep -aq '\[ss-cola\]' "$file" ||
            { echo "El ejecutable no contiene CS. Se cancela el envío." >&2; exit 1; }
    fi
    hash=$(sha256sum "$file" | cut -d' ' -f1)
fi
# Solo se insertan valores restringidos por las comprobaciones anteriores.
connect_console "action=$action; profile=$profile; hash=$hash; saved=${3:-none};" '
set -eu
cd /userdata/roms/ports/tunaskyward
[ -s tunaskyward ] && [ -f env.txt ] && [ "$(head -c6 data/sys/boot.bin)" = SOUP01 ] ||
    { echo "Falta una instalacion SOUP01 con env.txt"; exit 1; }
command -v pidof >/dev/null
closed() {
    if pidof tunaskyward >/dev/null; then echo "Cierra el juego primero"; exit 1; fi
}
closed
case "$action" in
    z2) grep -aq ss-z2-inicio tunaskyward || { echo "El ejecutable no tiene Z2"; exit 1; } ;;
    restaurar) [ -f "$saved/env.txt" ] && [ -f "$saved/listo" ] ||
        { echo "Respaldo no valido"; exit 1; } ;;
esac
dir=$(mktemp -d .mrt-XXXXXX)
cp env.txt "$dir/env.txt"
if [ -f launcher.log ]; then cp launcher.log "$dir/launcher.log"; fi
if [ "$action" = restaurar ]; then
    cp "$saved/env.txt" "$dir/config"
    if [ -s "$saved/tunaskyward" ]; then cp "$saved/tunaskyward" "$dir/nuevo"; fi
elif [ "$action" = normal ]; then
    sed -E "/^TUNA_SS_(CS|COLA|MRT|LOTES)=/d" env.txt > "$dir/config"
    printf "\nTUNA_SS_CS=0\nTUNA_SS_COLA=0\nTUNA_SS_MRT=0\nTUNA_SS_LOTES=0\n" >> "$dir/config"
else
    cs=0; cola=0
    if [ "$action" = enviar ]; then
        cat > "$dir/nuevo"
        echo "$hash  $dir/nuevo" | sha256sum -c -
        z=1; mrt=2
        if [ "$profile" = cs ]; then mrt=0; cs=2; cola=1; fi
    else
        z=2; mrt=0
    fi
    sed -E "/^TUNA_(SCALE|DEBUG|SS_(EFB|RENDER|COPIAS|LOTES|MENU|TILES|MULTIREC|PARES|FILA|FETCH|PRESENTA|VBO|POST|POSTFX|REGISTRO|REGION|PACK24|XFB|MRT|Z2|CS|COLA))=/d" env.txt > "$dir/config"
    cat >> "$dir/config" <<PROFILE

TUNA_DEBUG=0
TUNA_SCALE=1
TUNA_SS_EFB=3
TUNA_SS_RENDER=7
TUNA_SS_COPIAS=7
TUNA_SS_LOTES=0
TUNA_SS_MENU=3
TUNA_SS_TILES=1
TUNA_SS_MULTIREC=1
TUNA_SS_PARES=0
TUNA_SS_FILA=1
TUNA_SS_FETCH=1
TUNA_SS_PRESENTA=1
TUNA_SS_VBO=1
TUNA_SS_POST=0
TUNA_SS_POSTFX=0
TUNA_SS_REGISTRO=0
TUNA_SS_REGION=0
TUNA_SS_PACK24=0
TUNA_SS_XFB=0
TUNA_SS_Z2=$z
TUNA_SS_MRT=$mrt
TUNA_SS_CS=$cs
TUNA_SS_COLA=$cola
PROFILE
fi
if [ -s "$dir/nuevo" ]; then
    chmod +x "$dir/nuevo"
    [ -x "$dir/nuevo" ]
    cp tunaskyward "$dir/tunaskyward"
fi
closed
rollback() {
    if [ -f "$dir/tunaskyward" ]; then mv -f "$dir/tunaskyward" tunaskyward; fi
    cp "$dir/env.txt" env.txt
}
trap rollback EXIT
if [ -s "$dir/nuevo" ]; then mv -f "$dir/nuevo" tunaskyward; fi
mv -f "$dir/config" env.txt
touch "$dir/listo"
trap - EXIT
sync
echo "Listo. Abre el juego en Ports. Respaldo $dir"
if [ "$profile" = cs ] && [ "$action" = enviar ]; then echo "CS=2 COLA=1 LOTES=0 MRT=0"; fi
echo "Para deshacerlo usa la opcion restaurar con ese nombre de respaldo."
' < "$file"
