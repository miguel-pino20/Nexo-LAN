$ErrorActionPreference = 'Stop'

try {
    $wireshark = Join-Path $env:ProgramFiles 'Wireshark'
    $dumpcap = Join-Path $wireshark 'dumpcap.exe'
    $tshark = Join-Path $wireshark 'tshark.exe'
    if (!(Test-Path $dumpcap) -or !(Test-Path $tshark)) {
        throw 'Instala Wireshark con Npcap en su carpeta predeterminada.'
    }

    $adapter = Get-NetAdapter -Name 'Nexo-LAN Juegos'
    $addresses = @(Get-NetIPAddress -InterfaceIndex $adapter.ifIndex -AddressFamily IPv4 |
        Where-Object { $_.IPAddress -match '^10[.]79[.]4[.]([1-9]|1[0-6])$' })
    if ($adapter.Status -ne 'Up' -or $addresses.Count -ne 1) {
        throw 'Entra primero a la sala Online de Nexo-LAN. El TAP debe tener una sola direccion 10.79.4.x.'
    }
    $localIP = $addresses[0].IPAddress
    $captureDevice = '\Device\NPF_{' + $adapter.InterfaceGuid.ToString().Trim('{}') + '}'
    $folder = Join-Path ([Environment]::GetFolderPath('Desktop')) (
        'Prueba-TAP-' + $env:COMPUTERNAME + '-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
    New-Item -ItemType Directory -Path $folder | Out-Null
    $capture = Join-Path $folder 'trafico.pcapng'

    Write-Host "Equipo $env:COMPUTERNAME - IP de sala $localIP"
    Write-Host 'Ejecuta este archivo tambien en el otro Windows.'
    Write-Host 'Cuando ambos esten preparados, pulsa Enter en ambos e inicia la carrera con Fedora.'
    Read-Host 'Enter para capturar durante 90 segundos' | Out-Null
    & $dumpcap -i $captureDevice -p -f 'net 10.79.4.0/24 and (udp or tcp)' -a duration:90 -w $capture
    if ($LASTEXITCODE -ne 0) { throw 'Fallo la captura. Comprueba Npcap y los permisos de captura.' }

    $rows = @(& $tshark -r $capture -Y 'ip' -T fields -E separator=, `
        -e ip.src -e ip.dst -e ip.proto -e udp.srcport -e udp.dstport -e tcp.srcport -e tcp.dstport)
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo analizar la captura.' }
    $packets = @($rows | ConvertFrom-Csv -Header Source,Destination,Protocol,UDPSource,UDPDestination,TCPSource,TCPDestination)
    $summary = @("Equipo $env:COMPUTERNAME", "IP local $localIP", '')
    foreach ($last in 1..4) {
        $peer = "10.79.4.$last"
        if ($peer -eq $localIP) { continue }
        $sent = @($packets | Where-Object { $_.Source -eq $localIP -and $_.Destination -eq $peer }).Count
        $received = @($packets | Where-Object { $_.Source -eq $peer -and $_.Destination -eq $localIP }).Count
        $summary += "Par $peer - enviados $sent - recibidos $received"
    }
    $summary += ''
    $summary += 'Los conteos corresponden a trafico IP unicast observado en este TAP.'
    $summary += 'Cero paquetes puede indicar que el juego no intento comunicarse con ese puesto.'
    $summary += 'Trafico en ambos sentidos no demuestra por si solo sincronizacion correcta.'
    $summary += 'Compara las capturas de ambos Windows para comprobar la entrega entre ellos.'
    $summary | Set-Content -Path (Join-Path $folder 'resumen.txt') -Encoding UTF8
    $packets | Export-Csv -Path (Join-Path $folder 'paquetes.csv') -NoTypeInformation -Encoding UTF8
    $summary | ForEach-Object { Write-Host $_ }
    Write-Host "Archivos guardados en $folder"
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
} finally {
    Read-Host 'Enter para cerrar' | Out-Null
}
