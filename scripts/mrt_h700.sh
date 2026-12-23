#!/usr/bin/env bash
# WSL, KNULLI y una instalación SOUP01 existente. El juego se inicia desde Ports.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
invocation_dir=$PWD
cd "$root"
profile=mrt
if [[ ${1:-} == cs || ${1:-} == flujo ]]; then profile=$1; shift; fi
flow_mode=5
if [[ ${1:-} == sinc ]]; then profile=flujo; flow_mode=6; shift; fi
if [[ ${1:-} == directo ]]; then profile=flujo; flow_mode=8; shift; fi
if [[ ${1:-} == salida ]]; then profile=flujo; flow_mode=9; shift; fi
if [[ ${1:-} == preparacion ]]; then profile=flujo; flow_mode=10; shift; fi
if [[ ${1:-} == datos ]]; then profile=flujo; flow_mode=11; shift; fi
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
    normal) [[ $profile != mrt && $# -le 2 ]] || usage ;;
    restaurar)
        [[ $# == 3 ]] || usage
        if [[ $profile == flujo ]]; then
            [[ $3 =~ ^[.]flujo-[A-Za-z0-9]{6}$ ]] || usage
        else
            [[ $3 =~ ^[.]mrt-[A-Za-z0-9]{6}$ ]] || usage
        fi ;;
    *) usage ;;
esac
[[ $ip == KNULLI || $ip =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || usage
if [[ $action == iniciar || $action == compilar ]]; then
    command -v docker >/dev/null && docker info >/dev/null ||
        { echo 'Enciende Docker Desktop con integración WSL.' >&2; exit 1; }
    export JUEGO=SOUP01 TUNA_LIMPIAR=0
    if [[ $profile == flujo ]]; then
        options=()
        if [[ $flow_mode == 6 ]]; then options+=(--sincronia); fi
        if [[ $flow_mode == 8 ]]; then options+=(--directo); fi
        if [[ $flow_mode == 9 ]]; then options+=(--salida); fi
        if [[ $flow_mode == 10 ]]; then options+=(--preparacion); fi
        if [[ $flow_mode == 11 ]]; then options+=(--datos); fi
        python3 tools/runtime/actualizar_flujo.py "$WS" "${options[@]}"
    else
        python3 tools/runtime/actualizar_mrt.py "$WS"
    fi
    gx="$WS/runtime-skyward-soup01/tuna_gx/src"
    grep -q 'ss-mrt-inicio' "$gx/gl_renderer.cpp" && grep -q '\[ss-mrt\]' "$gx/host.cpp" &&
        grep -q 'ssDraw.take' "$gx/host.cpp" ||
        { echo 'No se aplicaron los parches MRT al runtime privado.' >&2; exit 1; }
    if [[ $profile == cs ]]; then
        grep -q 'ss-cs-inicio' "$gx/gl_renderer.cpp" && grep -q 'ss_cs::trial.report()' "$gx/host.cpp" ||
            { echo 'Falta la integración CS en la copia privada.' >&2; exit 1; }
    fi
    if [[ $profile == flujo ]]; then
        grep -q 'ss_flujo::trial.init' "$gx/gl_renderer.cpp" && grep -q 'ss_flujo::trial.report' "$gx/host.cpp" &&
            grep -q 'ssFlow.w.rowFrames' "$gx/gl_renderer.cpp" && grep -q 'tileIndices' "$gx/ss_menu.h" ||
            { echo 'Falta el paso 4.1 en la copia privada.' >&2; exit 1; }
    fi
    if [[ $flow_mode == 6 ]]; then
        grep -Fq 'ssAdvance.checkpoint' "$gx/gx_recorder.cpp" &&
            grep -Fq 'workerBuilder.ssStart' "$gx/gl_renderer.cpp" ||
            { echo 'Falta la preparación del paso 5 en la copia privada.' >&2; exit 1; }
    fi
    if [[ $flow_mode == 8 || $flow_mode == 9 ]]; then
        grep -Fq 'ssDirecto.init' "$gx/gl_renderer.cpp" &&
            grep -Fq '[ss-directo61]' "$gx/ss_efb_directo.h" &&
            grep -Eq 'ss_flujo::trial.mode(==|>=)8' "$gx/host.cpp" ||
            { echo 'Faltan los cambios del paso 6.1 en el runtime local.' >&2; exit 1; }
    fi
    if [[ $flow_mode == 9 ]]; then
        grep -Fq 'ssFlow.usesXfb()' "$gx/gl_renderer.cpp" &&
            grep -Fq '[ss-salida-inicio] rev=7' "$gx/host.cpp" &&
            grep -Fq 'bool usesXfb()' "$gx/ss_flujo.h" ||
            { echo 'Falta la integración de salida del paso 7.' >&2; exit 1; }
    fi
    if [[ $flow_mode == 10 || $flow_mode == 11 ]]; then
        grep -q ssPublishedNs "$gx/gx_record.h" && grep -q ssPublishedNs "$gx/gx_recorder.cpp" &&
        grep -q 'ss_prepara::window.report' "$gx/host.cpp" &&
        grep -q 'ss_prepara::window.take' "$gx/gl_renderer.cpp" ||
            { echo "Falta la integración de preparación del paso 8."; exit 1; }
    fi
    if [[ $flow_mode == 11 ]]; then
        grep -q 'ss_datos::sendIds' "$gx/gl_renderer.cpp" &&
        grep -q 'ss_datos::window.report' "$gx/host.cpp" &&
        grep -q 'ss-datos' "$gx/ss_datos.h" ||
            { echo "Falta la integración de datos del paso 9."; exit 1; }
    fi
    bash scripts/compilar_aarch64.sh
    if [[ $action == compilar && $profile != flujo ]]; then exit 0; fi
    if [[ $action == iniciar ]]; then action=enviar; fi
fi
connect_console() {
    echo "KNULLI en $ip. Introduce la contraseña de root cuando la pida SSH." >&2
    ssh -T -o ConnectTimeout=10 -o ServerAliveInterval=15 -o BatchMode=no \
        -o ControlPath=none -o PubkeyAuthentication=no -o PasswordAuthentication=yes \
        -o KbdInteractiveAuthentication=yes -o PreferredAuthentications=password,keyboard-interactive \
        "root@$ip" "$@"
}
if [[ $action == medir ]]; then
    if [[ $flow_mode == 11 ]]; then
        log=$(mktemp "$invocation_dir/launcher_paso9_XXXXXXXX.log")
    elif [[ $flow_mode == 10 ]]; then
        log=$(mktemp "$invocation_dir/launcher_paso8_XXXXXXXX.log")
    else
        log=$(mktemp "${TMPDIR:-/tmp}/tuna-mrt.XXXXXX")
    fi
    if ! connect_console 'cat /userdata/roms/ports/tunaskyward/launcher.log' > "$log" || [[ ! -s $log ]]; then
        rm -f -- "$log"
        echo 'No se pudo obtener el registro. Comprueba la IP, SSH y el arranque desde Ports.' >&2
        exit 1
    fi
    echo "Registro local guardado en $log"
    if [[ $profile == flujo ]]; then
        if [[ $flow_mode == 11 ]]; then
            python3 tools/analizar_datos.py "$log"
        elif [[ $flow_mode == 10 ]]; then
            python3 tools/analizar_preparacion.py "$log"
        elif [[ $flow_mode == 9 ]]; then
            python3 tools/analizar_flujo.py "$log" --salida
        elif [[ $flow_mode == 8 ]]; then
            python3 tools/analizar_flujo.py "$log" --directo
        elif [[ $flow_mode == 6 ]]; then
            python3 tools/analizar_flujo.py "$log" --sincronia
        else
            python3 tools/analizar_flujo.py "$log"
        fi
    elif [[ $profile == cs ]]; then
        python3 tools/analizar_mrt.py "$log" --cs
    else
        python3 tools/analizar_mrt.py "$log"
    fi
    exit 0
fi
file=/dev/null
hash=none
if [[ $action == enviar || $action == compilar ]]; then
    file="$(cd "$WS/../.." && pwd)/build-skyward-aarch64/tunaskyward"
    [[ -s $file ]] && grep -aq 'ss-mrt-inicio' "$file" && grep -aq '\[ss-mrt\]' "$file" ||
        { echo "Falta la compilación MRT en $file" >&2; exit 1; }
    if [[ $profile == cs ]]; then
        grep -aq 'ss-cs-inicio' "$file" && grep -aq '\[ss-cs\]' "$file" && grep -aq '\[ss-cola\]' "$file" ||
            { echo "El ejecutable no contiene CS. Se cancela el envío." >&2; exit 1; }
    fi
    if [[ $profile == flujo ]]; then
        for label in '[ss-flujo-inicio]' '[ss-flujo]' '[ss-flujo-cola]' '[ss-flujo-gpu]' '[ss-flujo-efb]' '[ss-gxhilo-inicio]' '[ss-freno]' '[ss-reverb]'; do
            LC_ALL=C grep -aFq "$label" "$file" ||
                { echo "Falta $label en el ejecutable. Se conserva la versión de la consola." >&2; exit 1; }
        done
        if [[ $flow_mode == 6 ]]; then
            LC_ALL=C grep -aFq '[ss-sinc]' "$file" && LC_ALL=C grep -aFq '[ss-sinc-152]' "$file" ||
                { echo "Falta el paso 5 en el ejecutable. Se conserva la versión de la consola." >&2; exit 1; }
        fi
        if [[ $flow_mode == 8 || $flow_mode == 9 ]]; then
            LC_ALL=C grep -aFq '[ss-directo-inicio]' "$file" && LC_ALL=C grep -aFq '[ss-directo] ruta=' "$file" &&
                LC_ALL=C grep -aFq '[ss-directo61]' "$file" && LC_ALL=C grep -aFq 'rev=61' "$file" ||
                { echo "El ejecutable carece del paso 6.1. Se cancela el envío." >&2; exit 1; }
        fi
        if [[ $flow_mode == 9 ]]; then
            LC_ALL=C grep -aFq '[ss-salida-inicio] rev=7' "$file" &&
                LC_ALL=C grep -aFq '[ss-salida] paso=' "$file" ||
                { echo "No se detectó el paso 7 en el ejecutable. Se conserva la versión instalada." >&2; exit 1; }
        fi
        if [[ $flow_mode == 11 ]]; then
            LC_ALL=C grep -aFq '[ss-datos-inicio] rev=9' "$file" &&
                LC_ALL=C grep -aFq '[ss-datos] paso=' "$file" ||
                { echo "Falta el paso 9 en el ejecutable. Se conserva la instalación."; exit 1; }
        fi
        if [[ $flow_mode == 10 || $flow_mode == 11 ]]; then
            LC_ALL=C grep -aFq '[ss-prepara-inicio] rev=8' "$file" &&
                LC_ALL=C grep -aFq '[ss-prepara] paso=' "$file" ||
                { echo "Falta el paso 8 en el ejecutable. Se conserva la instalación."; exit 1; }
        fi
        if [[ $action == compilar ]]; then echo "Flujo verificado en $file"; exit 0; fi
    fi
    hash=$(sha256sum "$file" | cut -d' ' -f1)
fi
# Solo se insertan valores restringidos por las comprobaciones anteriores.
connect_console "action=$action; profile=$profile; flow_mode=$flow_mode; hash=$hash; saved=${3:-none};" '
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
prefix=.mrt
if [ "$profile" = flujo ]; then prefix=.flujo; fi
dir=$(mktemp -d "$prefix-XXXXXX")
cp env.txt "$dir/env.txt"
if [ -f launcher.log ]; then cp launcher.log "$dir/launcher.log"; fi
if [ "$action" = restaurar ]; then
    cp "$saved/env.txt" "$dir/config"
    if [ -s "$saved/tunaskyward" ]; then cp "$saved/tunaskyward" "$dir/nuevo"; fi
elif [ "$profile" = flujo ]; then
    if [ "$action" = normal ]; then
        sed "/^TUNA_SS_FLUJO=/d" env.txt > "$dir/config"
    else
        cat > "$dir/nuevo"
        echo "$hash  $dir/nuevo" | sha256sum -c -
        sed -E "/^TUNA_(PROFILE|SYNC_LAG|SS_(LOTES|MENU|TILES|POST|FILA|PRESENTA|POSTFX|REGISTRO|Z2|FETCH|VBO|REGION|PACK24|RES|GXHILO|FRENO|REVERB|GPUTIEMPO|DLCONFIA|MRT|CS|COLA|XFB|FLUJO))=/d" env.txt > "$dir/config"
        if [ "$flow_mode" = 6 ] || [ "$flow_mode" = 8 ] || [ "$flow_mode" = 9 ] || [ "$flow_mode" = 10 ] || [ "$flow_mode" = 11 ]; then
            sed -E "/^TUNA_(UPLOAD_WORKER|CUT_AT_COPY|SYNC)=0[[:space:]]*$/d" "$dir/config" > "$dir/perfil"
            mv "$dir/perfil" "$dir/config"
        fi
        if [ -s "$dir/config" ]; then printf "\n" >> "$dir/config"; fi
        cat >> "$dir/config" <<FLOW
TUNA_SS_LOTES=0
TUNA_SS_MENU=3
TUNA_SS_TILES=1
TUNA_SS_POST=0
TUNA_SS_FILA=1
TUNA_SS_PRESENTA=1
TUNA_SS_POSTFX=0
TUNA_SS_REGISTRO=0
TUNA_SS_Z2=0
TUNA_SS_FETCH=1
TUNA_SS_VBO=1
TUNA_SS_REGION=0
TUNA_SS_PACK24=0
TUNA_SS_RES=100
TUNA_SS_GXHILO=1
TUNA_SS_FRENO=1
TUNA_SS_REVERB=1
TUNA_SS_FLUJO=$flow_mode
FLOW
    fi
elif [ "$action" = normal ]; then
    sed -E "/^TUNA_SS_(CS|COLA|MRT|LOTES|FLUJO)=/d" env.txt > "$dir/config"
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
    sed -E "/^TUNA_(SCALE|DEBUG|SS_(EFB|RENDER|COPIAS|LOTES|MENU|TILES|MULTIREC|PARES|FILA|FETCH|PRESENTA|VBO|POST|POSTFX|REGISTRO|REGION|PACK24|XFB|MRT|Z2|CS|COLA|FLUJO))=/d" env.txt > "$dir/config"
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
if [ "$profile" = flujo ] && [ "$action" = enviar ]; then echo "17 ajustes del perfil H700 y TUNA_SS_FLUJO=$flow_mode"; fi
echo "Para deshacerlo usa la opcion restaurar con ese nombre de respaldo."
' < "$file"
