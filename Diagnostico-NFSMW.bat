@echo off
setlocal
set "NEXO_DIAG=%~f0"
powershell.exe -NoProfile -Command "$code=Get-Content -LiteralPath $env:NEXO_DIAG | Select-Object -Skip 6; & ([scriptblock]::Create(($code -join [Environment]::NewLine)))"
pause
exit /b
$ErrorActionPreference='Stop'
$file=Join-Path ([Environment]::GetFolderPath('Desktop')) 'Diagnostico-NFSMW.txt'
function registrar($linea) {
    $linea | Tee-Object -FilePath $file -Append
}
function revisar($nombre, $accion) {
    registrar $nombre
    try {
        $datos=@(& $accion)
        if ($datos.Count) { registrar ($datos | Format-Table -AutoSize | Out-String -Width 200) }
        else { registrar 'Sin resultados' }
    } catch { registrar ('Error al consultar: '+$_.Exception.GetType().Name) }
}
"NFSMW $(Get-Date -Format s)" | Out-File $file
$procesos=@(Get-Process -Name speed -ErrorAction SilentlyContinue)
if (!$procesos.Count) { registrar 'Abre speed.exe y repite durante Connecting'; return }
revisar 'TAP' {
    Get-NetIPAddress -InterfaceAlias 'Nexo-LAN Juegos' -AddressFamily IPv4 |
        Select-Object IPAddress,PrefixLength,AddressState
}
revisar 'server.cfg junto a speed.exe' {
    $ruta=Join-Path (Split-Path $procesos[0].Path) 'server.cfg'
    Get-Content -LiteralPath $ruta | Where-Object { $_ -match '^\s*(ADDR|TRUST_MATCH|TRUST)\s*=' }
}
revisar 'IP de salida elegida por Windows (sin enviar datos)' {
    foreach ($destino in '10.79.4.254','159.153.253.82','10.79.4.1') {
        $udp=New-Object System.Net.Sockets.UdpClient
        try {
            $udp.Connect([ipaddress]$destino,9999)
            [pscustomobject]@{Destino=$destino;Origen=$udp.Client.LocalEndPoint.Address.ToString()}
        } finally { $udp.Close() }
    }
}
foreach ($n in 1..3) {
    registrar "Muestra $n - PID speed $($procesos.Id)"
    revisar 'TCP de speed y puerto 9900' {
        Get-NetTCPConnection | Where-Object { $_.OwningProcess -in $procesos.Id -or $_.LocalPort -eq 9900 } |
            Select-Object OwningProcess,LocalAddress,LocalPort,RemoteAddress,RemotePort,State
    }
    revisar 'UDP de speed y puertos 3658 y 9999' {
        Get-NetUDPEndpoint | Where-Object { $_.OwningProcess -in $procesos.Id -or $_.LocalPort -in 3658,9999 } |
            Select-Object OwningProcess,LocalAddress,LocalPort
    }
    if ($n -lt 3) { Start-Sleep -Seconds 2 }
}
Write-Host "Informe guardado en $file"
