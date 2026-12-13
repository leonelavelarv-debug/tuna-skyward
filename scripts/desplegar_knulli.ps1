# Copia Tuna Skyward a la consola (microSD o Samba) desde Windows.
#   cd C:\tuna-skyward
#   powershell -ExecutionPolicy Bypass -File scripts\desplegar_knulli.ps1
#   ... -Datos C:\juegos\SOUP01\DATA   copia también TU disco extraído (sys\ y files\)
#   ... -Ports K:\roms\ports           otra ruta (microSD en un lector); por omisión, Samba
#   ... -TunaKart D:\tuna-kart         si Tuna Kart no está en C:\tuna-kart
param(
  [string]$Ports = "\\KNULLI\share\roms\ports",
  [string]$Datos = "",
  [string]$TunaKart = "C:\tuna-kart"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path $Ports)) { throw "No existe $Ports (¿está encendida la consola con Samba, o conectada la microSD?)" }
$dst = Join-Path $Ports "tunaskyward"
New-Item -ItemType Directory -Force $dst | Out-Null

Write-Host "Lanzador..."
Copy-Item "$root\packaging\portmaster\Skyward Sword.sh" $Ports -Force
Copy-Item -Recurse -Force "$root\packaging\portmaster\tunaskyward\*" $dst

$build = Join-Path $TunaKart "build-skyward-aarch64"
$bin = Join-Path $build "tunaskyward"
if (Test-Path $bin) {
  Write-Host "Juego: tunaskyward ($([math]::Round((Get-Item $bin).Length/1MB,1)) MB)"
  Copy-Item $bin "$dst\tunaskyward" -Force
  foreach ($f in "dsp_coef.bin", "cacert.pem") {
    if (Test-Path "$build\$f") { Copy-Item "$build\$f" $dst -Force } else { Write-Host "AVISO: falta $build\$f" }
  }
  if (Test-Path "$build\wii_bootstrap") { Copy-Item -Recurse -Force "$build\wii_bootstrap" $dst }
} else { Write-Host "AVISO: no hay $bin (compila con: wsl bash scripts/compilar_aarch64.sh)" }

if ($Datos) {
  if (-not (Test-Path "$Datos\sys\fst.bin")) { throw "En $Datos no está sys\fst.bin (extrae el disco completo con Dolphin)" }
  Write-Host "Disco -> $dst\data (por Wi-Fi tarda bastante; con la microSD en la PC es más rápido)..."
  robocopy $Datos "$dst\data" /E /Z /COPY:D /NODCOPY /R:3 /W:5 /NFL /NDL | Out-Host
}

Write-Host "`nListo. Contenido de ${dst}:"
Get-ChildItem $dst | Select-Object Name, Length | Format-Table -AutoSize
