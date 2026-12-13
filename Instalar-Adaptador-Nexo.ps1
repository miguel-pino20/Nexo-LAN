# Instala únicamente un adaptador TAP dedicado a Nexo-LAN.
param([switch]$Comprobar)

$ErrorActionPreference = 'Stop'
$Nombre = 'Nexo-LAN Juegos'
$Url = 'https://github.com/OpenVPN/tap-windows6/releases/download/9.27.0/dist.win10.zip'
$Sha256 = '36e2609b7ceefedcb978ce5c48caf9e0e5af83423717c4e2e3c1d7ebca8f62a5'

function Obtener-Tap {
    Get-CimInstance Win32_NetworkAdapter -Filter "ServiceName = 'tap0901'" |
        Where-Object { $_.GUID }
}

try {
    $Existente = Get-NetAdapter -IncludeHidden | Where-Object { $_.Name -eq $Nombre }
    if ($Existente) {
        if (-not (Obtener-Tap | Where-Object { [guid]$_.GUID -eq [guid]$Existente.InterfaceGuid })) {
            throw "Ya hay otro adaptador llamado '$Nombre'. Cambia su nombre antes de continuar."
        }
        Write-Host "El adaptador '$Nombre' ya está instalado."
        exit 0
    }
    if ($Comprobar) { exit 2 }

    $Principal = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $Principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        $Argumentos = '-NoProfile -ExecutionPolicy Bypass -File "' + $PSCommandPath + '"'
        $Elevado = Start-Process -FilePath 'powershell.exe' -Verb RunAs -ArgumentList $Argumentos -Wait -PassThru
        exit $Elevado.ExitCode
    }

    $Arquitectura = switch ([System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()) {
        'X64'   { 'amd64' }
        'Arm64' { 'arm64' }
        'X86'   { 'i386' }
        default { throw 'Arquitectura de Windows no admitida.' }
    }

    $Antes = @(Obtener-Tap | ForEach-Object GUID)
    $Temporal = Join-Path ([IO.Path]::GetTempPath()) ('nexo-tap-' + [guid]::NewGuid())
    New-Item -Path $Temporal -ItemType Directory | Out-Null
    try {
        $Zip = Join-Path $Temporal 'tap.zip'
        Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $Zip
        if ((Get-FileHash -LiteralPath $Zip -Algorithm SHA256).Hash -ne $Sha256) {
            throw 'La descarga del controlador no coincide con la huella esperada.'
        }
        Expand-Archive -LiteralPath $Zip -DestinationPath $Temporal
        $Paquete = Join-Path $Temporal "dist.win10\$Arquitectura"
        $Inf = Join-Path $Paquete 'OemVista.inf'
        $Devcon = Join-Path $Paquete 'devcon.exe'
        $Catalogo = Get-AuthenticodeSignature -LiteralPath (Join-Path $Paquete 'tap0901.cat')
        if ($Catalogo.Status -ne 'Valid') {
            throw "Windows no pudo verificar la firma del controlador TAP: $($Catalogo.Status)."
        }

        & $Devcon install $Inf 'root\tap0901'
        if ($LASTEXITCODE -ne 0) {
            throw "La instalación de TAP devolvió el código $LASTEXITCODE."
        }
        for ($Intento = 0; $Intento -lt 20; $Intento++) {
            $Nuevos = @(Obtener-Tap | Where-Object { $_.GUID -notin $Antes -and $_.NetConnectionID })
            if ($Nuevos.Count -eq 1) { break }
            Start-Sleep -Milliseconds 500
        }
        if ($Nuevos.Count -ne 1) {
            throw 'No se pudo identificar un único adaptador TAP nuevo.'
        }
        Rename-NetAdapter -Name $Nuevos[0].NetConnectionID -NewName $Nombre
        Get-NetAdapter -Name $Nombre | Format-Table Name, InterfaceDescription, Status
        Write-Host "Adaptador '$Nombre' instalado."
    } finally {
        if (Test-Path -LiteralPath $Temporal) {
            Remove-Item -LiteralPath $Temporal -Recurse -Force
        }
    }
} catch {
    Write-Error -ErrorAction Continue $_
    exit 1
}
