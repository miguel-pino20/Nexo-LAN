"""Puente de tramas de juego sobre el encuentro UDP de Nexo-LAN."""

import asyncio
from collections import deque
import contextlib
import hmac
import os
from pathlib import Path
import secrets
import select
import shutil
import socket
import struct
import subprocess
import sys
import tempfile

from adaptador_lan import abrir_tap_linux, ejecutar_ip
from encuentro import MARCA_RELEVO


MARCA = b"NEXO-LAN3"
PUESTOS = "ABCDEFGHIJKLMNOP"
RED = bytes((10, 79, 4))
DIFUSION = b"\xff" * 6
MTU = 1200
INTERFAZ = "nexo-juego"


def ip(puesto):
    return RED + bytes((PUESTOS.index(puesto) + 1,))


def mac(puesto):
    return b"\x02NEXO" + ip(puesto)[-1:]


def destinos_trama(trama, origen, puestos, perfil):
    if not 34 <= len(trama) <= MTU + 14 or trama[6:14] != mac(origen) + b"\x08\x00":
        return ""
    cabecera = 14 + (trama[14] & 15) * 4
    longitud, fragmento = struct.unpack_from("!H2xH", trama, 16)
    if (trama[14] >> 4 != 4 or cabecera < 34 or cabecera + 4 > longitud + 14
            or longitud + 14 > len(trama) or fragmento & 0x3fff or trama[26:30] != ip(origen)):
        return ""
    salida, entrada = struct.unpack_from("!HH", trama, cabecera)
    protocolo = trama[23]
    rivales = puestos.replace(origen, "")
    if trama[:6] == DIFUSION:
        if (protocolo == 17 and entrada in perfil.get("difusion_udp", ())
                and trama[30:34] in (RED + b"\xff", b"\xff" * 4)):
            return rivales
        return ""
    puertos = perfil.get({6: "tcp", 17: "udp"}.get(protocolo), ())
    if salida in puertos or entrada in puertos:
        return next((p for p in rivales if trama[:6] == mac(p) and trama[30:34] == ip(p)), "")
    return ""


def localizar_wine(carpeta, ejecutables):
    if not sys.platform.startswith("linux"):
        raise ValueError("El puente de juego está disponible en Linux. El transporte por TAP en Windows sigue pendiente.")
    if not carpeta:
        raise ValueError("Selecciona la carpeta del juego antes de abrir una sala online.")
    ruta = Path(carpeta).expanduser().resolve()
    nombres = {nombre.casefold() for nombre in ejecutables}
    archivo = next((p for p in ruta.iterdir() if p.name.casefold() in nombres and p.is_file()), None)
    if archivo is None:
        raise ValueError("No se encontró el ejecutable del juego en la carpeta seleccionada.")
    prefijo = next((p for p in ruta.parents if (p / "system.reg").is_file() and (p / "drive_c").is_dir()), None)
    if prefijo is None or not archivo.resolve().is_relative_to(prefijo):
        raise ValueError("Selecciona la carpeta del juego dentro de su prefijo de Wine.")
    wine = shutil.which(os.environ.get("NEXO_NFS_WINE", "wine"))
    if not wine:
        raise ValueError("Se necesita Wine para abrir el juego dentro del adaptador.")
    return prefijo, archivo.relative_to(prefijo), wine


class PuenteJuego:
    def __init__(self, encuentro, perfil, al_cerrar):
        self.encuentro = encuentro
        self.perfil = perfil
        self.al_cerrar = al_cerrar
        self.puesto = encuentro.puesto
        self.puestos = PUESTOS[:encuentro.cupo]
        self.clave = encuentro.clave_juego
        self.bucle = asyncio.get_running_loop()
        self.canal = None
        self.proceso = None
        self.instancia = secrets.token_bytes(8)
        self.secuencia = 0
        self.recibidas = {}
        self.instancias_cerradas = {p: deque(maxlen=32) for p in self.puestos if p != self.puesto}

    async def abrir(self, configuracion):
        prefijo, ejecutable, wine = configuracion
        padre, hijo = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.canal = padre
        padre.setblocking(False)
        try:
            self.proceso = await asyncio.create_subprocess_exec(
                "unshare", "--user", "--map-root-user", "--net",
                sys.executable, "-B", str(Path(__file__).resolve()),
                str(hijo.fileno()), self.puesto, self.puestos, str(prefijo), str(ejecutable), wine,
                pass_fds=(hijo.fileno(),), stdout=asyncio.subprocess.DEVNULL)
        finally:
            hijo.close()
        respuesta = await asyncio.wait_for(self.bucle.sock_recv(padre, 2048), 60)
        if respuesta != b"LISTO":
            raise OSError(respuesta.decode("utf-8", errors="replace") or "No se pudo abrir la red del juego.")
        self.encuentro.recibir_juego = self.recibir
        self.bucle.add_reader(padre, self.enviar)

    def enviar(self):
        try:
            trama = self.canal.recv(MTU + 14)
        except BlockingIOError:
            return
        if not trama:
            self.bucle.remove_reader(self.canal)
            self.encuentro.recibir_juego = None
            self.al_cerrar()
            return
        destinos = destinos_trama(trama, self.puesto, self.puestos, self.perfil)
        if not destinos:
            return
        self.secuencia += 1
        cuerpo = self.puesto.encode() + self.instancia + struct.pack("!Q", self.secuencia) + trama
        paquete = MARCA + hmac.digest(self.clave, cuerpo, "sha256")[:16] + cuerpo
        ahora = self.bucle.time()
        for puesto in destinos:
            rutas = self.encuentro.rutas.get(puesto, ())
            if not rutas:
                continue
            ruta = max(rutas, key=lambda p: self.encuentro.vistos.get(p, 0), default=None)
            if ruta is not None and ahora - self.encuentro.vistos.get(ruta, 0) < 5:
                self.encuentro.udp.sendto(paquete, ruta)
            elif self.encuentro.invitacion.startswith("n2/"):
                cabecera = MARCA_RELEVO + self.encuentro.codigo.encode() + puesto.encode()
                self.encuentro.udp.sendto(cabecera + paquete, self.encuentro.servidor)

    def recibir(self, paquete, origen):
        inicio = len(MARCA) + 16
        if not paquete.startswith(MARCA) or not inicio + 34 + 17 <= len(paquete) <= inicio + MTU + 31:
            return
        cuerpo = paquete[inicio:]
        puesto = chr(cuerpo[0])
        rutas = self.encuentro.rutas.get(puesto, ())
        if not rutas or (origen != self.encuentro.servidor and origen not in rutas):
            return
        etiqueta = paquete[len(MARCA):inicio]
        if not hmac.compare_digest(etiqueta, hmac.digest(self.clave, cuerpo, "sha256")[:16]):
            return
        trama = cuerpo[17:]
        if self.puesto not in destinos_trama(trama, puesto, self.puestos, self.perfil):
            return

        # Un puesto puede volver a ocuparse después de cerrar y abrir el juego.
        instancia = cuerpo[1:9]
        secuencia = struct.unpack_from("!Q", cuerpo, 9)[0]
        anterior, mayor, vistos = self.recibidas.get(puesto, (instancia, 0, 0))
        if instancia != anterior:
            cerradas = self.instancias_cerradas[puesto]
            if instancia in cerradas:
                return
            cerradas.append(anterior)
            mayor, vistos = 0, 0
        diferencia = mayor - secuencia
        if diferencia >= 128 or (diferencia >= 0 and vistos & (1 << diferencia)):
            return
        if diferencia < 0:
            vistos = (vistos << min(-diferencia, 128)) & ((1 << 128) - 1)
        self.recibidas[puesto] = instancia, max(mayor, secuencia), vistos | (1 << max(diferencia, 0))
        with contextlib.suppress(BlockingIOError, BrokenPipeError):
            self.canal.send(trama)
            if origen == self.encuentro.servidor:
                self.encuentro.ultimo_relevo = self.bucle.time()

    async def cerrar(self):
        self.encuentro.recibir_juego = None
        if self.canal is not None:
            self.bucle.remove_reader(self.canal)
            self.canal.close()
            self.canal = None
        if self.proceso and self.proceso.returncode is None:
            try:
                await asyncio.wait_for(self.proceso.wait(), 8)
            except (TimeoutError, asyncio.TimeoutError):
                with contextlib.suppress(ProcessLookupError):
                    self.proceso.kill()
                await self.proceso.wait()


def ejecutar_juego(canal, puesto, puestos, origen, ejecutable, wine):
    raiz = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "nexo-lan"
    raiz.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="partida-", dir=raiz) as carpeta:
        subprocess.run(("cp", "-a", "--reflink=auto", origen + "/.", carpeta),
                       check=True, capture_output=True, text=True)
        ejecutar_ip("link", "set", "lo", "up")
        direccion = socket.inet_ntoa(ip(puesto)) + "/24"
        with abrir_tap_linux(INTERFAZ, direccion, mac(puesto), MTU) as tap:
            for rival in puestos.replace(puesto, ""):
                ejecutar_ip("neigh", "replace", socket.inet_ntoa(ip(rival)), "lladdr", mac(rival).hex(":"),
                             "nud", "permanent", "dev", INTERFAZ)
            archivo = Path(carpeta) / ejecutable
            entorno = {**os.environ, "WINEPREFIX": carpeta, "WINEDEBUG": "-all"}
            juego = subprocess.Popen((wine, "explorer", f"/desktop=Nexo-LAN-{puesto},960x540", archivo.name),
                                     cwd=archivo.parent, env=entorno, stdout=subprocess.DEVNULL)
            try:
                canal.send(b"LISTO")
                canal.setblocking(False)
                while juego.poll() is None:
                    listos, _, _ = select.select((tap, canal), (), (), 0.5)
                    for entrada in listos:
                        try:
                            if entrada == canal:
                                trama = canal.recv(MTU + 14)
                                if not trama:
                                    return
                                tap.write(trama)
                            else:
                                canal.send(tap.read(MTU + 14))
                        except BlockingIOError:
                            continue
            finally:
                wineserver = Path(wine).with_name("wineserver")
                with contextlib.suppress(OSError, subprocess.SubprocessError):
                    subprocess.run((wineserver, "-k"), env=entorno, timeout=3, check=False)
                try:
                    juego.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    juego.kill()
                    juego.wait()


if __name__ == "__main__":
    descriptor, *argumentos = sys.argv[1:]
    with socket.socket(fileno=int(descriptor)) as canal:
        try:
            ejecutar_juego(canal, *argumentos)
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            detalle = getattr(error, "stderr", None) or str(error)
            with contextlib.suppress(OSError):
                canal.send(detalle.encode()[:2048])
            sys.exit(1)
