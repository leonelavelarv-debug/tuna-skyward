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

if [ ! -f "$GAMEDIR/data/sys/fst.bin" ] || [ ! -d "$GAMEDIR/data/files" ]; then
  echo "Faltan los datos: $GAMEDIR/data/sys/fst.bin y data/files (extrae TU disco en la PC, ver README.md)"
  command -v pm_message >/dev/null && pm_message "Faltan los datos del juego en ports/tunaskyward/data"
  sleep 5
  exit 1
fi

ID=$(head -c 6 "$GAMEDIR/data/sys/boot.bin" 2>/dev/null)
[ "$ID" = "SOUP01" ] || echo "aviso: el disco dice '$ID'; este port es de la versión europea (SOUP01)"

BIN="$GAMEDIR/tunaskyward"
chmod +x "$BIN" 2>/dev/null
# Se ejecuta desde su carpeta: el runtime busca ahí portable.txt, dsp_coef.bin,
# cacert.pem y wii_bootstrap/.
if [ ! -x "$BIN" ]; then
  echo "No se puede ejecutar $BIN (¿falta, o la tarjeta está montada sin permisos de ejecución?)"
  command -v pm_message >/dev/null && pm_message "Falta ports/tunaskyward/tunaskyward (compílalo con scripts/compilar_aarch64.sh)"
  sleep 5
  exit 1
fi

# El runtime en modo portátil: Config.toml, NAND (partidas), caché y logs en
# tunaskyward/UserData, y el disco en tunaskyward/data.
touch "$GAMEDIR/portable.txt"
mkdir -p "$GAMEDIR/UserData" "$GAMEDIR/cache"
if [ ! -f "$GAMEDIR/UserData/Config.toml" ]; then
  sed "s#@DATA@#$GAMEDIR/data#" "$GAMEDIR/Config.plantilla.toml" > "$GAMEDIR/UserData/Config.toml"
fi

# Los 4 núcleos del A53 al máximo mientras se juega.
for c in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
  echo performance > "$c" 2>/dev/null
done

export TUNA_GAMEDIR="$GAMEDIR"
export TUNA_CACHE="${TUNA_CACHE:-$GAMEDIR/cache}"
export TUNA_FLIP="${TUNA_FLIP:-0}"
# Opciones sin recompilar: env.txt con líneas CLAVE=valor (ver env.ejemplo.txt).
if [ -f "$GAMEDIR/env.txt" ]; then
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    case "$line" in ''|'#'*) continue ;; esac
    case "$line" in *=*) export "${line%%=*}=${line#*=}"; echo "env.txt: $line" ;; esac
  done < "$GAMEDIR/env.txt"
fi
# Con TUNA_DEBUG/PETARI_GLVIS, Tuna GX ya manda sus shaders de depuración a
# /tmp/tuna_cache_vis. TUNA_CACHE no se cambia aquí: las capturas de R3 van
# junto a la caché, en tunaskyward/Capturas (visible por Samba), no en /tmp.
export SDL_AUDIODRIVER="${SDL_AUDIODRIVER:-alsa}"
echo "--- ldd"; ldd "$BIN"
echo "--- ejecutando"
"$BIN"
echo "codigo de salida: $?"
command -v pm_finish >/dev/null && pm_finish
