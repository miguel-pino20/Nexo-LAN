"""Interfaz TAP local para un puente de juego. No instala rutas de Internet."""

import argparse
from contextlib import contextmanager
import ipaddress
import os
from pathlib import Path
import select
import shutil
import socket
import struct
import subprocess
import sys


NOMBRE_WINDOWS = "Nexo-LAN Juegos"
CARPETA = Path(__file__).resolve().parent


def comando_adaptador(instalar=False):
    if sys.platform == "win32":
        orden = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-File", str(CARPETA / "Instalar-Adaptador-Nexo.ps1")]
        return orden if instalar else [*orden, "-Comprobar"]
    if not instalar:
        return [sys.executable, "-B", str(Path(__file__).resolve()), "--comprobar"]

    script = ("bash", str(CARPETA / "Instalar-Adaptador-Nexo.sh"), sys.executable)
    for terminal, opciones in (
        ("konsole", ("--separate", "-e")),
        ("gnome-terminal", ("--wait", "--")),
        ("xfce4-terminal", ("--disable-server", "--execute")),
        ("xterm", ("-e",)),
        ("x-terminal-emulator", ("-e",)),
    ):
        if shutil.which(terminal):
            return [terminal, *opciones, *script]
    if sys.stdin and sys.stdin.isatty():
        return script
    raise OSError("Abre una terminal y ejecuta Instalar-Adaptador-Nexo.sh desde la carpeta del launcher.")


def ejecutar_ip(*argumentos):
    subprocess.run(("ip", *argumentos), check=True, capture_output=True, text=True)


@contextmanager
def abrir_tap_linux(nombre, direccion, mac, mtu=1200):
    """Crea un TAP temporal en el espacio de red del proceso."""
    import fcntl

    interfaz = ipaddress.IPv4Interface(direccion)
    if not nombre.isascii() or not 1 <= len(nombre) <= 15:
        raise ValueError("El nombre de la interfaz debe tener de 1 a 15 caracteres ASCII.")
    if len(mac) != 6 or mac[0] & 1:
        raise ValueError("La dirección MAC debe ser unicast y tener seis bytes.")
    with open("/dev/net/tun", "r+b", buffering=0) as dispositivo:
        # IFF_TAP | IFF_NO_PI: entrega tramas Ethernet sin cabecera adicional.
        fcntl.ioctl(dispositivo, 0x400454CA, struct.pack("16sH22x", nombre.encode(), 0x1002))
        ejecutar_ip("link", "set", nombre, "address", mac.hex(":"), "mtu", str(mtu), "up")
        ejecutar_ip("addr", "add", str(interfaz), "brd", "+", "dev", nombre)
        ejecutar_ip("route", "replace", "broadcast", "255.255.255.255", "dev", nombre, "scope", "link")
        yield dispositivo


def comprobar_broadcast_linux():
    """Comprueba que un datagrama de usuario sale por el TAP como broadcast."""
    mac = bytes.fromhex("024e45584f01")
    mensaje = b"Nexo-LAN TAP"
    puerto = 49741
    with abrir_tap_linux("nexo-tap", "10.79.4.1/24", mac) as tap:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as emisor:
            emisor.bind(("10.79.4.1", 0))
            emisor.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            emisor.sendto(mensaje, ("255.255.255.255", puerto))
        while select.select((tap,), (), (), 1)[0]:
            trama = tap.read(2048)
            if trama[:14] != b"\xff" * 6 + mac + b"\x08\x00":
                continue
            if trama[23] == 17 and trama[30:34] == b"\xff" * 4 and trama[36:38] == struct.pack("!H", puerto):
                if trama[42:] == mensaje:
                    print("TAP de Linux operativo: un socket UDP emitió un broadcast por el adaptador.")
                    return
        raise OSError("No se recibió el broadcast a través del adaptador TAP.")


def comprobar_windows():
    orden = (
        "$ErrorActionPreference='Stop'; "
        f"$a=Get-NetAdapter -Name '{NOMBRE_WINDOWS}' -IncludeHidden; "
        "$tap=Get-CimInstance Win32_NetworkAdapter -Filter \"ServiceName = 'tap0901'\" | "
        "Where-Object { $_.GUID -and [guid]$_.GUID -eq [guid]$a.InterfaceGuid }; "
        "if (-not $tap) { throw 'El adaptador encontrado no es TAP-Windows6.' }; "
        "$a | Format-Table Name, InterfaceDescription, Status"
    )
    subprocess.run(("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", orden), check=True)


def main():
    argumentos = argparse.ArgumentParser(description=__doc__)
    argumentos.add_argument("--comprobar", action="store_true", help="Comprueba el adaptador del equipo")
    argumentos.add_argument("--interno", action="store_true", help=argparse.SUPPRESS)
    opciones = argumentos.parse_args()
    if not opciones.comprobar:
        argumentos.error("Indica --comprobar.")
    try:
        if sys.platform == "win32":
            comprobar_windows()
        elif sys.platform.startswith("linux"):
            if opciones.interno:
                comprobar_broadcast_linux()
            elif shutil.which("unshare") and shutil.which("ip"):
                subprocess.run(("unshare", "--map-current-user", "--keep-caps", "--net",
                                sys.executable, os.path.abspath(__file__), "--comprobar", "--interno"), check=True)
            else:
                raise OSError("Se requieren los comandos unshare e ip.")
        else:
            raise OSError("La comprobación está disponible en Linux y Windows.")
    except subprocess.CalledProcessError as error:
        print(error.stderr or str(error), file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
