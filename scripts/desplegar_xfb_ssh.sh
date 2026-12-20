#!/usr/bin/env bash
# WSL, sobre una instalación existente. OpenSSH pide la contraseña en la terminal.
set -euo pipefail
ip=${1:-KNULLI}
mode=${2:-2}
[[ ( $ip == KNULLI || $ip =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ) && $mode =~ ^[012]$ && $# -le 2 ]] || {
    echo 'Uso: bash scripts/desplegar_xfb_ssh.sh [IPv4] [0|1|2]' >&2
    exit 2
}
command -v ssh >/dev/null || { echo 'Falta openssh-client en WSL.' >&2; exit 1; }
bin=/mnt/c/tuna-kart/build-skyward-aarch64/tunaskyward
[[ -s $bin ]] && grep -aq 'ss-xfb-inicio' "$bin" || {
    echo "Falta la compilacion XFB en $bin" >&2
    exit 1
}
hash=$(sha256sum "$bin" | cut -d' ' -f1)
echo "Conectando a $ip por SSH. Escribe la clave de root cuando OpenSSH la solicite."
# OpenSSH lee la clave en la terminal. stdin transporta solo el binario.
ssh -T -o ConnectTimeout=10 -o ServerAliveInterval=15 \
    -o BatchMode=no -o ControlPath=none -o PubkeyAuthentication=no \
    -o PreferredAuthentications=password,keyboard-interactive \
    -o PasswordAuthentication=yes -o KbdInteractiveAuthentication=yes \
    "root@$ip" "hash=$hash; mode=$mode;" '
set -eu
cd /userdata/roms/ports/tunaskyward
[ -s tunaskyward ] && [ -f env.txt ] && [ "$(head -c6 data/sys/boot.bin)" = SOUP01 ] ||
    { echo "No se reconoce la instalacion SOUP01"; exit 1; }
command -v pidof >/dev/null
juego_cerrado() {
    if pidof tunaskyward >/dev/null; then echo "Cierra el juego primero"; exit 1; fi
}
juego_cerrado
tmp=$(mktemp -d .xfb.XXXXXX)
trap "rm -f $tmp/bin $tmp/env; rmdir $tmp" EXIT
cat > "$tmp/bin"
echo "$hash  $tmp/bin" | sha256sum -c -
chmod +x "$tmp/bin"
[ -x "$tmp/bin" ]
sed -E "/^TUNA_SS_(FETCH|VBO|PRESENTA|REGION|PACK24|XFB)=/d" env.txt > "$tmp/env"
printf "\nTUNA_SS_FETCH=1\nTUNA_SS_VBO=1\nTUNA_SS_PRESENTA=1\nTUNA_SS_REGION=0\nTUNA_SS_PACK24=0\nTUNA_SS_XFB=%s\n" "$mode" >> "$tmp/env"
juego_cerrado
backup="env.txt.bak-${tmp#.}"
cp env.txt "$backup"
mv -f "$tmp/bin" tunaskyward
mv -f "$tmp/env" env.txt
sync
echo "LISTO - XFB=$mode instalado y verificado. Respaldo $backup"
' < "$bin"
