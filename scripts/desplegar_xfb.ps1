# Windows PowerShell 5.1. Solo para una instalacion SOUP01 existente.
param([string]$IP = "KNULLI", [ValidateSet("0","1","2")][string]$Modo = "2")
$ErrorActionPreference = 'Stop'
$bin = 'C:\tuna-kart\build-skyward-aarch64\tunaskyward'
if (!(Test-Path -LiteralPath $bin -PathType Leaf)) { throw "Falta el ejecutable en $bin" }
function Test-KnulliPort([int]$Port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $task = $client.ConnectAsync($IP, $Port)
        return ($task.Wait(4500) -and $client.Connected)
    } catch { return $false }
    finally { $client.Dispose() }
}

function Test-XfbBuild {
    $stream = [IO.File]::OpenRead($bin)
    try {
        $buffer = New-Object byte[] 1048576
        $last = ''
        while (($n = $stream.Read($buffer, 0, $buffer.Length)) -gt 0) {
            $str = $last + [Text.Encoding]::ASCII.GetString($buffer, 0, $n)
            if ($str.Contains('ss-xfb-inicio')) { return $true }
            $last = $str.Substring([Math]::Max(0, $str.Length - 16))
        }
        return $false
    } finally { $stream.Dispose() }
}

# Probar el nombre de la consola antes de pedir una direccion nueva.
while ($true) {
    if ($IP -eq 'KNULLI' -or ($IP -match '^([0-9]{1,3}\.){3}[0-9]{1,3}$' -and
            ($IP -as [ipaddress]) -and ([ipaddress]$IP).ToString() -eq $IP)) {
        Write-Host "Comprobando SSH desde Windows en $IP ..."
        $ssh = Test-KnulliPort 22
        if ($ssh) { break }
        Write-Host 'SSH no responde. Comprobando Samba en el puerto 445...'
        if (Test-KnulliPort 445) { break }
        Write-Warning "Sin respuesta de $IP. Todavia no se ha pedido la clave."
    } else { Write-Warning 'Indica una IPv4 completa.' }
    $IP = (Read-Host 'IP actual en KNULLI > Configuracion de red (Enter cancela)').Trim()
    if (!$IP) { throw 'Envio cancelado. Se conserva la compilacion.' }
}
if (!(Test-XfbBuild)) { throw 'El ejecutable local no contiene la prueba XFB.' }
$hash = (Get-FileHash -LiteralPath $bin -Algorithm SHA256).Hash.ToLowerInvariant()
if ($ssh) {
    $exe = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh.exe'
    if (!(Test-Path -LiteralPath $exe)) {
        Write-Host 'Falta OpenSSH de Windows. Reintentando con WSL...'
        Set-Location -LiteralPath 'C:\tuna-skyward'
        wsl.exe bash scripts/desplegar_xfb_ssh.sh $IP $Modo
        if ($LASTEXITCODE -ne 0) { throw 'Fallo el envio desde WSL. Comprueba el cliente OpenSSH de Windows.' }
        return
    }
    Write-Host 'SSH disponible. Escribe la clave de root cuando OpenSSH la solicite.'
    # El descriptor 3 lleva el binario. El interprete lee el guion por otra tuberia.
    $remote = @'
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
cat <&3 > "$tmp/bin"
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
'@
    $remote = "hash=$hash; mode=$Modo" + [char]10 + $remote.Replace([string][char]13, '') + [char]10
    $encoded = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes($remote))
    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo.FileName = $exe
    $proc.StartInfo.UseShellExecute = $false
    $proc.StartInfo.RedirectStandardInput = $true
    $proc.StartInfo.Arguments = "-T -o ConnectTimeout=12 -o ServerAliveInterval=15 -o BatchMode=no -o ControlPath=none -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive -o PasswordAuthentication=yes -o KbdInteractiveAuthentication=yes root@$IP command -v base64 >/dev/null || exit 1; exec 3<&0; echo $encoded | base64 -d | sh"
    $stream = [IO.File]::OpenRead($bin)
    try {
        if (!$proc.Start()) { throw 'No se pudo iniciar OpenSSH.' }
        $sendError = $null
        try { $stream.CopyTo($proc.StandardInput.BaseStream) }
        catch { $sendError = $_.Exception.Message }
        finally { $proc.StandardInput.BaseStream.Close() }
        $proc.WaitForExit()
        if ($proc.ExitCode -ne 0 -or $sendError) {
            throw "SSH termino con codigo $($proc.ExitCode). Revisa el mensaje de SSH anterior. $sendError"
        }
    } finally { $stream.Dispose(); $proc.Dispose() }
    return
}

Write-Host 'Puerto 445 disponible. Usando la carpeta compartida de KNULLI...'
$share = "\\$IP\share"
$dst = "$share\roms\ports\tunaskyward"
Write-Host "Introduce la clave de KNULLI para $share."
net.exe use $share '*' /user:root /persistent:no
if ($LASTEXITCODE -ne 0) { throw 'Samba no pudo iniciar sesion. Revisa el error de Windows anterior.' }
$cfg = "$dst\env.txt"
$target = "$dst\tunaskyward"
if (!(Test-Path -LiteralPath $cfg -PathType Leaf) -or !(Test-Path -LiteralPath $target -PathType Leaf)) {
    throw "No se encontro la instalacion en $dst."
}
$boot = [IO.File]::OpenRead("$dst\data\sys\boot.bin")
try {
    $id = New-Object byte[] 6
    if ($boot.Read($id,0,6) -ne 6 -or [Text.Encoding]::ASCII.GetString($id) -cne 'SOUP01') {
        throw 'No se reconoce el disco SOUP01.'
    }
} finally { $boot.Dispose() }
$tag = [guid]::NewGuid().ToString('N')
$tmp = "$target.$tag.tmp"
$backup = "$cfg.bak-xfb.$tag"
$old = "$target.bak-xfb.$tag"
try {
    Copy-Item -LiteralPath $bin -Destination $tmp
    if ((Get-FileHash -LiteralPath $tmp -Algorithm SHA256).Hash -ne $hash) {
        throw 'La copia no coincide. Se conserva el ejecutable anterior.'
    }
    Copy-Item -LiteralPath $cfg -Destination $backup
    $lines = @([IO.File]::ReadAllLines($cfg) | Where-Object { $_ -notmatch '^TUNA_SS_(FETCH|VBO|PRESENTA|REGION|PACK24|XFB)=' })
    $lines += @('TUNA_SS_FETCH=1','TUNA_SS_VBO=1','TUNA_SS_PRESENTA=1','TUNA_SS_REGION=0','TUNA_SS_PACK24=0',"TUNA_SS_XFB=$Modo")
    [IO.File]::WriteAllText("$cfg.$tag.tmp", ($lines -join "`n") + "`n", [Text.UTF8Encoding]::new($false))
    Move-Item -LiteralPath $target -Destination $old
    try {
        Move-Item -LiteralPath $tmp -Destination $target
        Copy-Item -LiteralPath "$cfg.$tag.tmp" -Destination $cfg -Force
        if (!([IO.File]::ReadAllLines($cfg) -contains "TUNA_SS_XFB=$Modo")) { throw 'Fallo la verificacion de env.txt.' }
    } catch {
        if (Test-Path -LiteralPath $target) { Move-Item -LiteralPath $target -Destination $tmp }
        Move-Item -LiteralPath $old -Destination $target
        Copy-Item -LiteralPath $backup -Destination $cfg -Force
        throw
    }
    Remove-Item -LiteralPath $old
    Write-Host "LISTO - XFB=$Modo instalado por Samba. Respaldo $backup" -ForegroundColor Green
} finally {
    Remove-Item -LiteralPath $tmp,"$cfg.$tag.tmp" -ErrorAction SilentlyContinue
}
