#!/usr/bin/env bash
# Prepara Ubuntu (WSL) para Tuna Skyward.
set -e
sudo apt-get update
sudo apt-get install -y gcc python3 python3-numpy python3-pil fonts-dejavu-core ffmpeg git
# astcenc (texturas ASTC para la Mali): binario oficial de ARM
if ! command -v astcenc >/dev/null; then
  sudo apt-get install -y curl unzip
  url=$(curl -s https://api.github.com/repos/ARM-software/astc-encoder/releases/latest \
        | grep -o 'https://[^"]*linux-x64[^"]*\.zip' | head -1)
  if [ -n "$url" ]; then
    rm -rf /tmp/astc && curl -sL -o /tmp/astc.zip "$url" && unzip -qo /tmp/astc.zip -d /tmp/astc
    bin=$(find /tmp/astc -name 'astcenc-avx2' -type f | head -1)
    [ -z "$bin" ] && bin=$(find /tmp/astc -name 'astcenc-sse4.1' -type f | head -1)
    [ -n "$bin" ] && sudo install -m755 "$bin" /usr/local/bin/astcenc
  fi
fi
command -v astcenc >/dev/null && echo "astcenc OK: $(command -v astcenc)" \
  || echo "AVISO: sin astcenc -> Tuna usará ETC2/16-bit (funciona, ocupa más)"
echo
echo "Para extraer el disco: Dolphin (Windows) -> clic derecho en el juego -> Propiedades ->"
echo "Sistema de archivos -> clic derecho en el disco -> 'Extraer todo' a C:\\juegos\\SOUP01"
echo "y luego: python3 skyward.py cook /mnt/c/juegos/SOUP01 -o skyward.pak"
