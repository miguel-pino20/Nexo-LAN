"""Auxiliar TAP de Windows para las salas de Nexo-LAN."""

import argparse
import asyncio
import contextlib
import csv
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import subprocess
import sys
import tempfile
import threading

from adaptador_lan import NOMBRE_WINDOWS
from puente_juego import DIFUSION, ERROR_ADAPTADOR, MTU, PUESTOS, destinos_trama, ip, mac


MAX_MENSAJE = 2048
ARP = b"\x08\x06\x00\x01\x08\x00\x06\x04"
IPV4 = b"\x08\x00"
MASCARA = "24"
REGLA = "Nexo-LAN-TAP"
SALIR = b"NEXO-SALIR"
CERRADO = b"NEXO-CERRADO"
ENLACE = re.compile(rb'(?mi)^[ \t]*#?[ \t]*ADDR[ \t]*=[^\r\n]*')


def mensaje(datos):
    return struct.pack("!H", len(datos)) + datos


async def leer_mensaje(lector):
    longitud = struct.unpack("!H", await lector.readexactly(2))[0]
    if not 1 <= longitud <= MAX_MENSAJE:
        raise ValueError("Mensaje inválido del adaptador.")
    return await lector.readexactly(longitud)


def leer_bloque(lector):
    cabecera = lector.read(2)
    if not cabecera:
        return b""
    if len(cabecera) != 2:
        raise ConnectionError("Se cerró el canal del adaptador.")
    longitud = struct.unpack("!H", cabecera)[0]
    if not 1 <= longitud <= MAX_MENSAJE:
        raise ValueError("Mensaje inválido del launcher.")
    datos = lector.read(longitud)
    if len(datos) != longitud:
        raise ConnectionError("Se cerró el canal del adaptador.")
    return datos


def salida_tap(trama, puesto, puestos, fisica):
    """Devuelve (trama al puente, respuesta ARP local)."""
    if len(trama) < 14 or trama[6:12] != fisica:
        return b"", b""
    if trama[12:14] == IPV4 and len(trama) >= 34 and trama[26:30] == ip(puesto):
        return trama[:6] + mac(puesto) + trama[12:], b""
    if (len(trama) >= 42 and trama[12:22] == ARP + b"\x00\x01"
            and trama[22:32] == fisica + ip(puesto)):
        rival = next((p for p in puestos if p != puesto and ip(p) == trama[38:42]), None)
        if rival:
            direccion = mac(rival)
            respuesta = (fisica + direccion + ARP + b"\x00\x02" + direccion + ip(rival)
                         + fisica + ip(puesto))
            return b"", respuesta
    return b"", b""


def entrada_tap(trama, puesto, fisica):
    if len(trama) < 34 or trama[12:14] != IPV4:
        return b""
    if trama[:6] == DIFUSION:
        return trama
    if trama[:6] == mac(puesto) and trama[30:34] == ip(puesto):
        return fisica + trama[6:]
    return b""


def powershell(orden, **variables):
    entorno = {**os.environ, **{f"NEXO_{k}": str(v) for k, v in variables.items()}}
    inicio = "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
    respuesta = subprocess.run(
        ("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", inicio + orden),
        env=entorno, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        encoding="utf-8", errors="replace", timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
    if respuesta.returncode:
        raise OSError(respuesta.stderr.strip() or "No se pudo preparar TAP-Windows6.")
    return respuesta.stdout.strip()


def datos_tap():
    orden = """
    $a=Get-NetAdapter -Name $env:NEXO_NOMBRE -IncludeHidden
    $w=Get-CimInstance Win32_NetworkAdapter -Filter "ServiceName = 'tap0901'" |
        Where-Object { $_.GUID -and [guid]$_.GUID -eq [guid]$a.InterfaceGuid }
    if (-not $w) { throw 'Nexo-LAN Juegos debe ser un adaptador TAP-Windows6.' }
    $i=Get-NetIPInterface -InterfaceIndex $a.ifIndex -AddressFamily IPv4 -PolicyStore ActiveStore
    $d=Get-NetIPAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv4 -PolicyStore ActiveStore -ErrorAction SilentlyContinue |
        Where-Object { $_.PrefixOrigin -eq 'Manual' -and $_.IPAddress -notlike '169.254.*' }
    $ajenas=$d | Where-Object {
        $_.PrefixLength -ne 24 -or $_.IPAddress -notmatch '^10[.]79[.]4[.]([1-9]|1[0-9]|20)$'
    }
    if ($ajenas) { throw 'El adaptador dedicado ya tiene una dirección IPv4 manual ajena a Nexo-LAN.' }
    if (Get-NetRoute -InterfaceIndex $a.ifIndex -DestinationPrefix '0.0.0.0/0' -PolicyStore ActiveStore -ErrorAction SilentlyContinue) {
        throw 'El adaptador dedicado tiene una puerta de enlace configurada.'
    }
    @{guid=$a.InterfaceGuid.ToString(); index=$a.ifIndex; mac=$a.MacAddress;
      dhcp=$i.Dhcp.ToString(); auto=$i.AutomaticMetric.ToString();
      metric=$i.InterfaceMetric; mtu=$i.NlMtu} | ConvertTo-Json -Compress
    """
    return json.loads(powershell(orden, NOMBRE=NOMBRE_WINDOWS))


def puertos(perfil):
    resultado = {}
    for clave in ("tcp", "udp", "difusion_udp"):
        valores = perfil.get(clave, [])
        if not isinstance(valores, list) or len(valores) > 16 or any(
                type(v) is not int or not 1 <= v <= 65535 for v in valores):
            raise ValueError("Perfil de red inválido.")
        resultado[clave] = set(valores)
    return resultado["tcp"], resultado["udp"] | resultado["difusion_udp"]


@contextlib.contextmanager
def configurar_red(tap, puesto, perfil):
    tcp, udp = puertos(perfil)
    variables = dict(INDICE=tap["index"], NOMBRE=NOMBRE_WINDOWS, IP=socket.inet_ntoa(ip(puesto)),
                     MASCARA=MASCARA, MTU=MTU, REGLA=REGLA,
                     TCP=",".join(map(str, sorted(tcp))), UDP=",".join(map(str, sorted(udp))),
                     AUTO=tap["auto"], METRICA=tap["metric"], MTU_ANTERIOR=tap["mtu"], DHCP=tap["dhcp"])
    iniciar = """
    $i=[int]$env:NEXO_INDICE
    # El TAP ya está abierto en exclusiva. Recupera direcciones de una sesión interrumpida.
    Get-NetIPAddress -InterfaceIndex $i -AddressFamily IPv4 -PolicyStore ActiveStore -ErrorAction SilentlyContinue |
        Where-Object { $_.PrefixOrigin -eq 'Manual' -and $_.PrefixLength -eq 24 -and $_.IPAddress -match '^10[.]79[.]4[.]([1-9]|1[0-9]|20)$' } |
        Remove-NetIPAddress -Confirm:$false
    New-NetIPAddress -InterfaceIndex $i -IPAddress $env:NEXO_IP -PrefixLength ([int]$env:NEXO_MASCARA) -PolicyStore ActiveStore | Out-Null
    Set-NetIPInterface -InterfaceIndex $i -AddressFamily IPv4 -AutomaticMetric Disabled -InterfaceMetric 1 -NlMtuBytes ([int]$env:NEXO_MTU) -PolicyStore ActiveStore
    foreach ($par in @(@{t='TCP'; p=$env:NEXO_TCP}, @{t='UDP'; p=$env:NEXO_UDP})) {
        if ($par.p) {
            $n="$env:NEXO_REGLA-$($par.t)"
            Remove-NetFirewallRule -Name $n -ErrorAction SilentlyContinue
            New-NetFirewallRule -Name $n -DisplayName $n -InterfaceAlias $env:NEXO_NOMBRE -Direction Inbound -Action Allow -Protocol $par.t -LocalPort ($par.p -split ',') -RemoteAddress '10.79.4.0/24' | Out-Null
        }
    }
    for ($n=0; $n -lt 20; $n++) {
        if (Get-NetIPAddress -InterfaceIndex $i -IPAddress $env:NEXO_IP -AddressState Preferred -ErrorAction SilentlyContinue) { exit 0 }
        Start-Sleep -Milliseconds 250
    }
    throw 'Windows no llegó a activar la dirección IPv4 del adaptador de la sala.'
    """
    restaurar = """
    $i=[int]$env:NEXO_INDICE
    Remove-NetFirewallRule -Name "$env:NEXO_REGLA-TCP","$env:NEXO_REGLA-UDP" -ErrorAction SilentlyContinue
    Remove-NetIPAddress -InterfaceIndex $i -IPAddress $env:NEXO_IP -PolicyStore ActiveStore -Confirm:$false -ErrorAction SilentlyContinue
    if ($env:NEXO_AUTO -eq 'Enabled') {
        Set-NetIPInterface -InterfaceIndex $i -AddressFamily IPv4 -AutomaticMetric Enabled -NlMtuBytes ([int]$env:NEXO_MTU_ANTERIOR) -PolicyStore ActiveStore
    } else {
        Set-NetIPInterface -InterfaceIndex $i -AddressFamily IPv4 -AutomaticMetric Disabled -InterfaceMetric ([int]$env:NEXO_METRICA) -NlMtuBytes ([int]$env:NEXO_MTU_ANTERIOR) -PolicyStore ActiveStore
    }
    Set-NetIPInterface -InterfaceIndex $i -AddressFamily IPv4 -Dhcp $env:NEXO_DHCP -PolicyStore ActiveStore
    """
    try:
        powershell(iniciar, **variables)
        yield
    finally:
        error_pendiente = sys.exc_info()[0] is not None
        try:
            powershell(restaurar, **variables)
        except (OSError, subprocess.SubprocessError):
            if not error_pendiente:
                raise


@contextlib.contextmanager
def abrir_tap(guid):
    import _overlapped
    import _winapi
    import ctypes
    from ctypes import wintypes
    from uuid import UUID

    dispositivo = rf"\\.\Global\{{{UUID(guid)}}}.tap"
    handle = _winapi.CreateFile(dispositivo, 0xC0000000, 0, 0, 3, 0x40000000, 0)
    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        ioctl = kernel.DeviceIoControl
        ioctl.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                          wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID)
        ioctl.restype = wintypes.BOOL
        resultado = kernel.GetOverlappedResult
        resultado.argtypes = (wintypes.HANDLE, wintypes.LPVOID,
                              ctypes.POINTER(wintypes.DWORD), wintypes.BOOL)
        resultado.restype = wintypes.BOOL
        def cambiar_estado(activar):
            operacion = _overlapped.Overlapped()
            estado = wintypes.DWORD(activar)
            bytes_io = wintypes.DWORD()
            if not ioctl(handle, 0x00220018, ctypes.byref(estado), ctypes.sizeof(estado),
                         ctypes.byref(estado), ctypes.sizeof(estado), ctypes.byref(bytes_io), operacion.address):
                if ctypes.get_last_error() != 997 or not resultado(
                        handle, operacion.address, ctypes.byref(bytes_io), True):
                    raise ctypes.WinError(ctypes.get_last_error())

        cambiar_estado(True)
        try:
            yield handle
        finally:
            with contextlib.suppress(OSError):
                cambiar_estado(False)
    finally:
        _winapi.CloseHandle(handle)


def transportar_tap(canal, lector, handle, puesto, puestos, fisica, perfil):
    import _winapi

    fin = threading.Event()
    errores = []
    escritura = threading.Lock()

    def escribir_tap(trama):
        with escritura:
            operacion, _ = _winapi.WriteFile(handle, trama, True)
            if _winapi.WaitForSingleObject(operacion.event, 3000) != 0:
                operacion.cancel()
                raise OSError("TAP-Windows6 no aceptó la trama.")
            operacion.GetOverlappedResult(True)

    def leer_tap():
        try:
            while not fin.is_set():
                operacion, _ = _winapi.ReadFile(handle, 1600, True)
                while not fin.is_set() and _winapi.WaitForSingleObject(operacion.event, 200) != 0:
                    pass
                if fin.is_set():
                    operacion.cancel()
                    return
                operacion.GetOverlappedResult(True)
                al_puente, arp = salida_tap(operacion.getbuffer(), puesto, puestos, fisica)
                if arp:
                    escribir_tap(arp)
                if al_puente:
                    # Prueba sin reinyección de broadcast en el anfitrión.
                    # La MAC virtual evita recapturar la copia como tráfico saliente.
                    if (puesto != "A" and al_puente[:6] == DIFUSION and destinos_trama(
                            al_puente, puesto, PUESTOS, perfil)):
                        escribir_tap(al_puente)
                    canal.sendall(mensaje(al_puente))
        except OSError as error:
            if not fin.is_set():
                errores.append(error)
                with contextlib.suppress(OSError):
                    canal.shutdown(socket.SHUT_RD)

    hilo = threading.Thread(target=leer_tap)
    hilo.start()
    try:
        while trama := leer_bloque(lector):
            if trama == SALIR:
                break
            salida = entrada_tap(trama, puesto, fisica)
            if salida:
                escribir_tap(salida)
    finally:
        fin.set()
        hilo.join(timeout=4)
        if hilo.is_alive():
            with contextlib.suppress(OSError):
                canal.shutdown(socket.SHUT_RDWR)
            hilo.join()
    if errores:
        raise errores[0]


def ejecutar_auxiliar(puerto, token):
    with socket.create_connection(("127.0.0.1", puerto), timeout=10) as canal, canal.makefile("rb") as lector:
        canal.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        canal.sendall(mensaje(token.encode("ascii")))
        configuracion = json.loads(leer_bloque(lector))
        puesto, puestos, perfil = configuracion["puesto"], configuracion["puestos"], configuracion["perfil"]
        if (puesto not in puestos or len(puesto) != 1 or not PUESTOS.startswith(puestos)
                or not 1 <= len(puestos) <= len(PUESTOS)):
            raise ValueError("Puesto de sala inválido.")
        try:
            tap = datos_tap()
            fisica = bytes.fromhex(tap["mac"].replace("-", ""))
            with abrir_tap(tap["guid"]) as handle, configurar_red(tap, puesto, perfil):
                canal.sendall(mensaje(b"LISTO"))
                canal.settimeout(None)
                transportar_tap(canal, lector, handle, puesto, puestos, fisica, perfil)
            canal.sendall(mensaje(CERRADO))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            with contextlib.suppress(OSError):
                canal.sendall(mensaje((ERROR_ADAPTADOR + str(error).encode())[:MAX_MENSAJE]))
            raise


def escritura_atomica(ruta, contenido):
    with tempfile.NamedTemporaryFile(dir=ruta.parent, delete=False) as archivo:
        temporal = Path(archivo.name)
        archivo.write(contenido)
    try:
        temporal.replace(ruta)
    finally:
        temporal.unlink(missing_ok=True)


def configurar_servidor(original, *, legado=False):
    # %%bind elige la interfaz según la ruta al destino. Usar una IP del
    # TAP sin asignar a jugadores evita la ruta local a la IP propia.
    # Solo para reconocer copias de la versión que también alteraba TRUST_MATCH.
    campos = rb'(?:ADDR|TRUST_MATCH)' if legado else b'ADDR'
    return re.sub(
        rb'(?mi)^([ \t]*' + campos + rb'[ \t]*=[ \t]*%%bind\(")159\.153\.253\.82("\)[ \t]*)(?=\r?$)',
        rb'\g<1>10.79.4.254\g<2>', original)


def preparar_most_wanted(ejecutable, puesto):
    if ejecutable.name.casefold() != "speed.exe" or puesto != "A":
        return lambda: None
    ruta = ejecutable.with_name("server.cfg")
    respaldo = ruta.with_name("server.cfg.antes-nexo-lan")
    # Recupera únicamente cambios reconocibles de versiones anteriores.
    if respaldo.exists():
        original = respaldo.read_bytes()
        actual = ruta.read_bytes()
        anterior = ENLACE.sub(b'ADDR=%%bind("10.79.4.1")', original, count=1)
        anterior_trust = re.sub(
            rb'(?mi)^[ \t]*TRUST_MATCH[ \t]*=[^\r\n]*',
            b'TRUST_MATCH=%%bind("10.79.4.1")', anterior)
        if actual in (anterior, anterior_trust, configurar_servidor(original),
                      configurar_servidor(original, legado=True)):
            escritura_atomica(ruta, original)
            respaldo.unlink()
        elif actual == original:
            respaldo.unlink()
        else:
            raise OSError(f"Hay una copia previa de server.cfg. Revisa {respaldo}.")
    if os.environ.get("NEXO_CFG_ORIGINAL") == "1" or not ruta.exists():
        return lambda: None
    original = ruta.read_bytes()
    temporal = configurar_servidor(original)
    if temporal == original:
        return lambda: None
    with respaldo.open("xb") as archivo:
        archivo.write(original)
    escritura_atomica(ruta, temporal)

    def restaurar():
        if ruta.read_bytes() == temporal:
            escritura_atomica(ruta, original)
            respaldo.unlink()

    return restaurar


def juego_abierto(nombre):
    resultado = subprocess.check_output(
        ("tasklist.exe", "/FI", f"IMAGENAME eq {nombre}", "/FO", "CSV", "/NH"),
        text=True, errors="replace", timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
    return any(fila and fila[0].casefold() == nombre.casefold() for fila in csv.reader(resultado.splitlines()))


class AdaptadorWindows:
    def __init__(self, puesto, puestos, perfil, entregar, al_cerrar):
        self.configuracion = dict(puesto=puesto, puestos=puestos, perfil=perfil)
        self.entregar = entregar
        self.al_cerrar = al_cerrar
        self.servidor = None
        self.escritor = None
        self.tarea = None
        self.juego = None
        self.tarea_juego = None
        self.relevo_tcp = None
        self.restaurar = None
        self.cerrando = False
        self.cerrado = asyncio.Event()

    async def abrir(self, ejecutable):
        if await asyncio.to_thread(juego_abierto, ejecutable.name):
            raise ValueError("Cierra el juego antes de abrirlo dentro de la red de Nexo-LAN.")
        bucle = asyncio.get_running_loop()
        conexion = bucle.create_future()
        token = secrets.token_hex(24)

        async def admitir(lector, escritor):
            try:
                recibido = await asyncio.wait_for(leer_mensaje(lector), 3)
                if not conexion.done() and hmac.compare_digest(recibido, token.encode("ascii")):
                    conexion.set_result((lector, escritor))
                    return
            except (OSError, ValueError, asyncio.IncompleteReadError, asyncio.TimeoutError):
                pass
            escritor.close()

        self.servidor = await asyncio.start_server(admitir, "127.0.0.1", 0)
        puerto = self.servidor.sockets[0].getsockname()[1]
        try:
            argumentos = subprocess.list2cmdline(("-B", str(Path(__file__).resolve()), str(puerto), token))
            entorno = {**os.environ, "NEXO_PYTHON": sys.executable, "NEXO_ARGUMENTOS": argumentos}
            orden = ("$p=Start-Process -Verb RunAs -FilePath $env:NEXO_PYTHON "
                     "-ArgumentList $env:NEXO_ARGUMENTOS -PassThru -ErrorAction Stop")
            permisos = await asyncio.create_subprocess_exec(
                "powershell.exe", "-NoProfile", "-Command", orden, env=entorno)
            try:
                if await asyncio.wait_for(permisos.wait(), 90):
                    raise OSError("Windows no autorizó el auxiliar del adaptador.")
            finally:
                if permisos.returncode is None:
                    with contextlib.suppress(ProcessLookupError):
                        permisos.kill()
                    await permisos.wait()
            lector, self.escritor = await asyncio.wait_for(conexion, 30)
        finally:
            self.servidor.close()
            if not conexion.done():
                conexion.cancel()
            elif not conexion.cancelled() and self.escritor is None:
                conexion.result()[1].close()

        self.escritor.write(mensaje(json.dumps(self.configuracion).encode()))
        await self.escritor.drain()
        try:
            respuesta = await asyncio.wait_for(leer_mensaje(lector), 45)
        except asyncio.IncompleteReadError as error:
            raise OSError("El auxiliar de Windows se cerró antes de preparar el adaptador.") from error
        if respuesta != b"LISTO":
            detalle = respuesta.removeprefix(ERROR_ADAPTADOR).decode("utf-8", errors="replace")
            raise OSError(detalle or "No se pudo preparar el adaptador de Windows.")
        self.difusiones = 0
        self.registro = Path.home() / "Nexo-difusion.txt"
        if self.configuracion["puesto"] == "A":
            with contextlib.suppress(OSError):
                self.registro.write_text("Prueba sin copia local. Difusiones TAP: 0", encoding="utf8")
        self.tarea = asyncio.create_task(self.leer(lector))
        self.restaurar = preparar_most_wanted(ejecutable, self.configuracion["puesto"])
        self.juego = await asyncio.create_subprocess_exec(str(ejecutable), cwd=ejecutable.parent)
        if self.cerrado.is_set():
            with contextlib.suppress(ProcessLookupError):
                self.juego.terminate()
            raise OSError("El adaptador de Windows se cerró al arrancar el juego.")
        self.tarea_juego = asyncio.create_task(self.vigilar_juego())
        if (os.environ.get("NEXO_RELEVO_TCP") == "1" and ejecutable.name.lower() == "speed.exe"
                and self.configuracion["puesto"] == "A"):
            from relevo_nfsmw import iniciar
            permitidos = {socket.inet_ntoa(ip(p)) for p in self.configuracion["puestos"] if p != "A"}
            self.relevo_tcp = asyncio.create_task(iniciar(self.juego, permitidos))

    async def esperar_ventana(self):
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32")
        callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = (callback, wintypes.LPARAM)
        user32.IsWindowVisible.argtypes = (wintypes.HWND,)
        user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        encontrada = False

        @callback
        def comprobar(ventana, _):
            nonlocal encontrada
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(ventana, ctypes.byref(pid))
            if pid.value == self.juego.pid and user32.IsWindowVisible(ventana):
                encontrada = True
            return not encontrada

        bucle = asyncio.get_running_loop()
        limite = bucle.time() + 90
        while self.juego.returncode is None and bucle.time() < limite:
            user32.EnumWindows(comprobar, 0)
            if encontrada:
                return True
            await asyncio.sleep(0.4)
        if self.juego.returncode is not None:
            raise OSError("El juego se cerró antes de mostrar su ventana.")
        return False

    async def leer(self, lector):
        try:
            while True:
                datos = await leer_mensaje(lector)
                if datos == CERRADO:
                    return
                if datos.startswith(ERROR_ADAPTADOR):
                    if not self.cerrando:
                        self.al_cerrar(datos[len(ERROR_ADAPTADOR):].decode("utf-8", errors="replace"))
                    return
                if (self.configuracion["puesto"] == "A" and datos[:6] == DIFUSION
                        and destinos_trama(datos, "A", PUESTOS, self.configuracion["perfil"])):
                    self.difusiones += 1
                    if self.difusiones <= 10 or self.difusiones % 100 == 0:
                        with contextlib.suppress(OSError):
                            self.registro.write_text(f"Prueba sin copia local. Difusiones TAP: al menos {self.difusiones}", encoding="utf8")
                self.entregar(datos)
        except (OSError, ValueError, asyncio.IncompleteReadError):
            if not self.cerrando:
                self.al_cerrar("Se cerró el auxiliar del adaptador de Windows.")
        finally:
            self.cerrado.set()

    async def vigilar_juego(self):
        codigo = await self.juego.wait()
        if not self.cerrando:
            self.al_cerrar(f"El juego se cerró con código {codigo}." if codigo else "")

    def escribir(self, trama):
        if (not self.cerrando and self.escritor and not self.escritor.is_closing()
                and self.escritor.transport.get_write_buffer_size() < 65536):
            self.escritor.write(mensaje(trama))
            return True
        return False

    async def cerrar(self):
        self.cerrando = True
        try:
            if self.relevo_tcp:
                self.relevo_tcp.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self.relevo_tcp
            if self.juego is not None and self.juego.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    self.juego.terminate()
                await self.juego.wait()
            if self.escritor and self.tarea and not self.cerrado.is_set():
                with contextlib.suppress(OSError, TimeoutError, asyncio.TimeoutError):
                    self.escritor.write(mensaje(SALIR))
                    await self.escritor.drain()
                    await asyncio.wait_for(self.cerrado.wait(), 25)
        finally:
            for tarea in (self.tarea, self.tarea_juego):
                if tarea:
                    tarea.cancel()
            if self.escritor:
                self.escritor.close()
                with contextlib.suppress(OSError):
                    await self.escritor.wait_closed()
                self.escritor = None
            if self.servidor:
                await self.servidor.wait_closed()
                self.servidor = None
            if self.restaurar:
                self.restaurar()
                self.restaurar = None


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("puerto", type=int)
    p.add_argument("token")
    args = p.parse_args()
    ejecutar_auxiliar(args.puerto, args.token)
