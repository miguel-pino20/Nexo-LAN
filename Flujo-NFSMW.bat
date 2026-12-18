@echo off
setlocal
set "NEXO_DIAG=%~f0"
powershell.exe -NoProfile -Command "$code=Get-Content -LiteralPath $env:NEXO_DIAG | Select-Object -Skip 6; & ([scriptblock]::Create(($code -join [Environment]::NewLine)))"
pause
exit /b
$ErrorActionPreference='Stop'
$tool=Join-Path $env:ProgramFiles 'Wireshark\tshark.exe'
if (!(Test-Path $tool)) { throw 'Se requiere Wireshark con Npcap.' }
$devices=@(& $tool -D)
$loop=$devices | Where-Object { $_ -match 'NPF_Loopback' } | Select-Object -First 1
if (!$loop) { throw 'No se encontro Npcap Loopback. Comprueba Npcap.' }
$interfaces=@('-i',($loop -split '\. ')[0])
$tap=Get-NetAdapter -Name 'Nexo-LAN Juegos' -ErrorAction SilentlyContinue
if ($tap -and $tap.Status -eq 'Up') {
    $guid=$tap.InterfaceGuid.ToString().Trim('{}')
    $line=$devices | Where-Object { $_ -like "*$guid*" } | Select-Object -First 1
    if ($line) { $interfaces+=@('-i',($line -split '\. ')[0]) }
}
$nombre='NFSMW-'+(Get-Date -Format 'yyyyMMdd-HHmmss')+'.csv'
$file=Join-Path ([Environment]::GetFolderPath('Desktop')) $nombre
$filtro='ip and (tcp port 9900 or udp port 3658 or udp port 9999)'
Write-Host "Captura local de 40 segundos. Interfaces: $interfaces"
Write-Host 'Al aparecer Capturing on, vuelve al juego y pulsa Create Server.'
& $tool -n -f $filtro @interfaces -a duration:40 -T fields -E header=y -E separator=, -E occurrence=f `
    -e frame.time_relative -e frame.interface_id -e ip.src -e ip.dst -e tcp.stream `
    -e tcp.srcport -e tcp.dstport -e tcp.flags -e tcp.len -e tcp.seq -e tcp.ack `
    -e tcp.analysis.retransmission -e udp.srcport -e udp.dstport -e udp.length |
    Set-Content -Encoding ASCII -LiteralPath $file
if ($LASTEXITCODE -ne 0) { throw 'Fallo la captura. Revisa los permisos de Npcap.' }
Write-Host "Informe: $file"
if (@(Get-Content -LiteralPath $file -TotalCount 2).Count -lt 2) { Write-Warning 'Sin paquetes observados.' }
