# Copia Tuna Skyward a la consola (microSD o Samba) desde Windows.
#   cd C:\tuna-skyward
#   powershell -ExecutionPolicy Bypass -File scripts\desplegar_knulli.ps1
#   ... -Datos C:\juegos\SOUP01\DATA   copia también TU disco extraído (sys\ y files\)
#   ... -Ports K:\roms\ports           otra ruta (microSD en un lector); por omisión, Samba
#   ... -TunaKart D:\tuna-kart         si Tuna Kart no está en C:\tuna-kart
param(
  [string]$Ports = "\\KNULLI\share\roms\ports",
  [string]$Datos = "",
  [string]$TunaKart = "C:\tuna-kart",
  [string]$Usuario = "root",
  [switch]$UsarSesion
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$build = Join-Path $TunaKart "build-skyward-aarch64"
$bin = Join-Path $build "tunaskyward"
if (-not (Test-Path -LiteralPath $bin -PathType Leaf) -or (Get-Item -LiteralPath $bin).Length -eq 0) {
  throw "Falta el ejecutable $bin. Compila con wsl bash scripts/compilar_aarch64.sh"
}
# Solo para Samba. net.exe lee la clave en la terminal sin guardarla.
if (!$UsarSesion -and $Ports -match '^(\\\\[^\\]+\\[^\\]+)(?:\\|$)') {
  $recurso = $Matches[1]
  Write-Host "Acceso a $recurso como $Usuario. Introduce la contraseña de KNULLI."
  net.exe use $recurso '*' "/user:$Usuario" /persistent:no
  if ($LASTEXITCODE -ne 0) {
    throw "Falló el acceso a $recurso. Revisa la dirección y el mensaje de Windows. Si ya tienes una sesión válida, usa -UsarSesion."
  }
}
if (-not (Test-Path $Ports)) { throw "No existe $Ports (¿está encendida la consola con Samba, o conectada la microSD?)" }
$dst = Join-Path $Ports "tunaskyward"
function Test-SkywardData([string]$Path) {
  foreach ($file in "sys\boot.bin", "sys\fst.bin", "sys\main.dol", "files\rels.arc") {
    $item = Join-Path $Path $file
    if (-not (Test-Path -LiteralPath $item -PathType Leaf) -or (Get-Item -LiteralPath $item).Length -eq 0) {
      throw "Falta o está vacío $item. Indica la carpeta DATA con -Datos."
    }
  }
  $stream = [IO.File]::OpenRead((Get-Item -LiteralPath "$Path\sys\boot.bin").FullName)
  try {
    $bytes = New-Object byte[] 6
    if ($stream.Read($bytes, 0, 6) -ne 6 -or [Text.Encoding]::ASCII.GetString($bytes) -cne "SOUP01") {
      throw "Este ejecutable necesita el disco europeo SOUP01."
    }
  } finally { $stream.Dispose() }
}

if ($Datos) { Test-SkywardData $Datos } else { Test-SkywardData "$dst\data" }
New-Item -ItemType Directory -Force $dst | Out-Null
if ($Datos) {
  Write-Host "Disco -> $dst\data (por Wi-Fi tarda bastante; con la microSD en la PC es más rápido)..."
  robocopy $Datos "$dst\data" /E /Z /COPY:D /NODCOPY /R:3 /W:5 /NFL /NDL | Out-Host
  if ($LASTEXITCODE -ge 8) { throw "Robocopy falló con código $LASTEXITCODE. La copia está incompleta." }
  Test-SkywardData "$dst\data"
}

# Paquete opcional de PC. Mantener la copia anterior mientras se transfiere.
$pack = Join-Path $root "build-gpu\texturas.tgx"
if (Test-Path -LiteralPath $pack -PathType Leaf) {
  $res = Join-Path $dst "recursos"
  New-Item -ItemType Directory -Force $res | Out-Null
  $target = Join-Path $res "texturas.tgx"
  $temp = Join-Path $res ("texturas." + [guid]::NewGuid().ToString("N") + ".tmp")
  Write-Host "Texturas H700 -> $target"
  try {
    Copy-Item -LiteralPath $pack -Destination $temp
    if ((Get-Item -LiteralPath $pack).Length -ne (Get-Item -LiteralPath $temp).Length) {
      throw "Copia de texturas incompleta."
    }
    Move-Item -LiteralPath $temp -Destination $target -Force
  } finally {
    if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Force }
  }
}

Copy-Item -Recurse -Force "$root\packaging\portmaster\tunaskyward\*" $dst
Write-Host "Juego: tunaskyward ($([math]::Round((Get-Item $bin).Length/1MB,1)) MB)"
Copy-Item $bin "$dst\tunaskyward" -Force
if (Test-Path "$build\ayuda-mpls\visor") {
  New-Item -ItemType Directory -Force "$dst\ayuda-mpls" | Out-Null
  Copy-Item -Force "$build\ayuda-mpls\*" "$dst\ayuda-mpls"
}
foreach ($f in "dsp_coef.bin", "cacert.pem") {
  if (Test-Path "$build\$f") { Copy-Item "$build\$f" $dst -Force } else { Write-Warning "Falta $build\$f" }
}
if (Test-Path "$build\wii_bootstrap") { Copy-Item -Recurse -Force "$build\wii_bootstrap" $dst }
Copy-Item "$root\packaging\portmaster\Skyward Sword.sh" $Ports -Force

Write-Host "`nListo. Contenido de ${dst}:"
Get-ChildItem $dst | Select-Object Name, Length | Format-Table -AutoSize
