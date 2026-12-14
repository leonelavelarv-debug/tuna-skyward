#!/bin/bash
# Zelda Skyward Sword — port nativo con Tuna (RG35XX H / KNULLI).
# Necesita el disco extraído de TU Skyward Sword PAL (SOUP01) en
# tunaskyward/data (sys/ y files/) y el ejecutable compilado en tu PC
# (tuna-skyward: scripts/compilar_aarch64.sh).

PORTSDIR="$(cd "$(dirname "$0")" && pwd)"
GAMEDIR="$PORTSDIR/tunaskyward"
cd "$GAMEDIR" || exit 1
exec > "$GAMEDIR/launcher.log" 2>&1
echo "== Tuna Skyward $(date)"

for d in /opt/system/Tools/PortMaster /opt/tools/PortMaster "$HOME/.local/share/PortMaster" \
         /userdata/system/.local/share/PortMaster /userdata/roms/ports/PortMaster /roms/ports/PortMaster; do
  if [ -f "$d/control.txt" ]; then controlfolder="$d"; break; fi
done
echo "PortMaster: ${controlfolder:-NO ENCONTRADO}"
if [ -n "$controlfolder" ]; then
  source "$controlfolder/control.txt"
  [ -f "$controlfolder/mod_${CFW_NAME}.txt" ] && source "$controlfolder/mod_${CFW_NAME}.txt"
  get_controls
  export SDL_GAMECONTROLLERCONFIG="$sdl_controllerconfig"
fi

governors=()
previous=()
finish_skyward() {
  local rc=$? i
  trap - EXIT
  for i in "${!governors[@]}"; do
    printf '%s\n' "${previous[i]}" > "${governors[i]}" || echo "No pude restaurar ${governors[i]}"
  done
  if command -v pm_finish >/dev/null; then (pm_finish); fi
  exit "$rc"
}
trap finish_skyward EXIT

fail_launch() {
  echo "$1"
  if command -v pm_message >/dev/null; then pm_message "$1"; fi
  exit 1
}

for f in sys/boot.bin sys/fst.bin sys/main.dol files/rels.arc; do
  [ -s "$GAMEDIR/data/$f" ] || fail_launch "Falta o está vacío tunaskyward/data/$f"
done
ID=$(head -c 6 "$GAMEDIR/data/sys/boot.bin")
[ "$ID" = "SOUP01" ] || fail_launch "Se requiere SOUP01 (Europa). Disco detectado '$ID'."

BIN="$GAMEDIR/tunaskyward"
chmod +x "$BIN" 2>/dev/null
[ -s "$BIN" ] && [ -x "$BIN" ] || fail_launch "Falta el ejecutable tunaskyward o la tarjeta no permite ejecutarlo."

mkdir -p "$GAMEDIR/cache" && bash "$GAMEDIR/configurar.sh" "$GAMEDIR" "$GAMEDIR/data" \
  || fail_launch "No pude preparar UserData/Config.toml. Revisa el espacio y los permisos de la tarjeta."

export TUNA_SS_ESPADA="${TUNA_SS_ESPADA:-natural}"
export TUNA_GAMEDIR="$GAMEDIR"
export TUNA_CACHE="${TUNA_CACHE:-$GAMEDIR/cache}"
export TUNA_FLIP="${TUNA_FLIP:-0}"
if [ -f "$GAMEDIR/env.txt" ]; then
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    case "$line" in ''|'#'*) continue ;; esac
    if [[ $line =~ ^(TUNA_|PETARI_|SDL_)[A-Za-z0-9_]+= ]]; then
      export "$line"
      echo "env.txt: ${line%%=*}"
    else
      echo "env.txt: opción no reconocida"
    fi
  done < "$GAMEDIR/env.txt"
fi

# Varios núcleos pueden compartir la misma política de frecuencia.
for c in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
  [ -w "$c" ] && read -r old < "$c" || continue
  [ "$old" != performance ] || continue
  if echo performance > "$c"; then
    governors+=("$c")
    previous+=("$old")
  fi
done
# Con TUNA_DEBUG/PETARI_GLVIS, Tuna GX ya manda sus shaders de depuración a
# /tmp/tuna_cache_vis. TUNA_CACHE no se cambia aquí: las capturas de R3 van
# junto a la caché, en tunaskyward/Capturas (visible por Samba), no en /tmp.
export SDL_AUDIODRIVER="${SDL_AUDIODRIVER:-alsa}"
echo "--- ldd"; ldd "$BIN"
echo "--- ejecutando"
"$BIN"
rc=$?
echo "codigo de salida: $rc"
exit "$rc"
