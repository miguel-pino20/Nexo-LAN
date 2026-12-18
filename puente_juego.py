"""Puente de tramas de juego sobre el encuentro UDP de Nexo-LAN."""

import asyncio
from collections import deque
import contextlib
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import select
import shlex
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import unicodedata

from adaptador_lan import abrir_tap_linux, ejecutar_ip
from encuentro import MARCA_RELEVO


MARCA = b"NEXO-LAN3"
PUESTOS = "ABCDEFGHIJKLMNOPQRST"
RED = bytes((10, 79, 4))
DIFUSION = b"\xff" * 6
MTU = 1200
INTERFAZ = "nexo-juego"
ERROR_ADAPTADOR = b"NEXO-ERROR "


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


def localizar_juego(carpeta, ejecutables):
    if sys.platform != "win32" and not sys.platform.startswith("linux"):
        raise ValueError("El puente de juego está disponible en Linux y Windows.")
    if not carpeta:
        raise ValueError("Selecciona la carpeta del juego antes de abrir una sala online.")
    ruta = Path(carpeta).expanduser().resolve()
    nombres = {nombre.casefold() for nombre in ejecutables}
    archivo = next((p for p in ruta.iterdir() if p.name.casefold() in nombres and p.is_file()), None)
    if archivo is None:
        raise ValueError("No se encontró el ejecutable del juego en la carpeta seleccionada.")
    return archivo.resolve()


def proceso_juego(proceso, nombre):
    if (proceso / "comm").read_text().strip().casefold() == nombre:
        return True
    # Blur cambia el nombre del hilo principal a Game Master al arrancar.
    if nombre != "blur.exe":
        return False
    programa = (proceso / "cmdline").read_bytes().split(b"\0", 1)[0]
    return programa.replace(b"\\", b"/").rsplit(b"/", 1)[-1].lower() == b"blur.exe"


def estado_nexo():
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "nexo-lan"


def archivo_sala(ejecutable):
    clave = hashlib.sha256(os.fsencode(ejecutable)).hexdigest()[:24]
    return estado_nexo() / f"red-juego-{clave}.json"


def prefijo_lutris(ejecutable):
    return shlex.join((sys.executable, "-B", str(Path(__file__).resolve()), "--lutris", str(ejecutable)))


def versiones_wine():
    datos = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    bases = (datos / "lutris/runners/wine",
             Path.home() / ".var/app/net.lutris.Lutris/data/lutris/runners/wine")
    opciones = {}
    encontrados = set()
    sistema = shutil.which("wine")
    if sistema:
        try:
            version = subprocess.check_output((sistema, "--version"), text=True, timeout=2,
                                              stderr=subprocess.DEVNULL).strip()
        except (OSError, subprocess.SubprocessError):
            version = ""
        opciones[f"Wine del sistema ({version})" if version else "Wine del sistema"] = sistema
        encontrados.add(Path(sistema).resolve())
    for base in bases:
        for archivo in sorted(base.glob("*/bin/wine")):
            real = archivo.resolve()
            if ((archivo.parents[1] / "proton").is_file() or real in encontrados
                    or not archivo.is_file() or not os.access(archivo, os.X_OK)):
                continue
            nombre = archivo.parents[1].name
            opciones[f"{nombre} (Flatpak)" if base == bases[1] else nombre] = str(archivo)
            encontrados.add(real)
    protones = (
        *bases,
        datos / "Steam/compatibilitytools.d",
        datos / "Steam/steamapps/common",
        datos / "umu/compatibilitytools",
        Path.home() / ".steam/root/compatibilitytools.d",
        Path.home() / ".steam/steam/compatibilitytools.d",
        Path.home() / ".var/app/com.valvesoftware.Steam/data/Steam/compatibilitytools.d",
        Path("/usr/share/steam/compatibilitytools.d"),
        Path("/usr/local/share/steam/compatibilitytools.d"),
    )
    for base in protones:
        for archivo in sorted(base.glob("*/proton")):
            if not archivo.is_file() or not os.access(archivo, os.X_OK):
                continue
            carpeta = archivo.parent.resolve()
            if carpeta in encontrados:
                continue
            nombre = archivo.parent.name
            etiqueta = f"{nombre} (Proton)"
            if etiqueta in opciones:
                etiqueta = f"{nombre} ({base})"
            opciones[etiqueta] = str(carpeta)
            encontrados.add(carpeta)
    return opciones


def localizar_umu():
    sistema = shutil.which("umu-run")
    if sistema:
        return sistema
    datos = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    for base in (datos / "lutris/runtime", Path("/usr/share"), Path("/usr/local/share"),
                 Path.home() / ".var/app/net.lutris.Lutris/data/lutris/runtime"):
        archivo = base / "umu/umu-run"
        if archivo.is_file() and os.access(archivo, os.X_OK):
            return str(archivo)
    raise ValueError("Para iniciar el Proton seleccionado se necesita umu-run instalado.")


def prefijo_wine(ejecutable, wine):
    if not shutil.which("setpriv"):
        raise ValueError("Para abrir el juego automáticamente se necesita setpriv (util-linux).")
    ruta = Path(wine)
    binario = ruta / "proton" if ruta.is_dir() else ruta
    if not binario.is_file() or not os.access(binario, os.X_OK):
        raise ValueError("La versión de Wine o Proton seleccionada ya no está disponible.")
    for carpeta in ejecutable.parents:
        if (carpeta / "system.reg").is_file() and ejecutable.is_relative_to(carpeta / "drive_c"):
            return carpeta
    raise ValueError("Selecciona el ejecutable dentro de una instalación de Wine o Proton.")


def datos_red(pid):
    base = Path("/proc") / str(pid) / "ns"
    return {nombre: os.readlink(base / nombre) for nombre in ("user", "net")}


def lanzar_con_lutris(ejecutable, comando):
    if not comando:
        raise ValueError("Falta el comando que entrega Lutris.")
    ejecutable = Path(ejecutable).resolve()
    try:
        datos = json.loads(archivo_sala(ejecutable).read_text())
        pid = int(datos["pid"])
        activa = pid > 0 and datos_red(pid) == datos["red"]
    except (OSError, ValueError, KeyError, TypeError):
        activa = False
    if not activa:
        os.execvp(comando[0], comando)

    registro = estado_nexo() / f"wine-{ejecutable.stem}-{datos['puesto']}.log"
    print(f"Nexo-LAN: usando el ejecutable de Lutris dentro de la red de la sala. Registro: {registro}", flush=True)
    with registro.open("wb", buffering=0) as salida:
        entorno = os.environ.copy()
        entorno["WINEDEBUG"] = entorno.get("NEXO_WINEDEBUG") or entorno.get("WINEDEBUG") or "-all,err+all"
        entorno["UMU_RUNTIME_UPDATE"] = "0"
        resultado = subprocess.run(
            ("nsenter", "--preserve-credentials", "-t", str(pid), "-U", "-n", "--", *comando),
            env=entorno, stdout=salida, stderr=subprocess.STDOUT, check=False)
        salida.write(f"\nNexo-LAN: Lutris terminó con código {resultado.returncode}.\n".encode())
    return resultado.returncode


class PuenteJuego:
    def __init__(self, encuentro, perfil, al_cerrar):
        self.encuentro = encuentro
        self.perfil = perfil
        self.al_cerrar = al_cerrar
        self.puesto = encuentro.puesto
        self.puestos = PUESTOS[:encuentro.cupo]
        self.clave = encuentro.clave_juego
        self.permite_relevo = perfil.get("relevo", True)
        self.bucle = asyncio.get_running_loop()
        self.canal = None
        self.windows = None
        self.proceso = None
        self.detalle_cierre = ""
        self.ruta_registro = None
        self.registro_sala = None
        self.bloqueo_sala = None
        self.instancia = secrets.token_bytes(8)
        self.secuencia = 0
        self.diagnostico = None
        self.registro_tcp = None
        self.eventos_tcp = 0
        if (sys.platform.startswith("linux") and self.puesto != "A"
                and 9900 in perfil.get("tcp", ())):
            with contextlib.suppress(OSError):
                ruta = Path.home() / "Nexo-cliente-9900.txt"
                ruta.write_text("Inicio de sala. Esperando TCP 9900\n", encoding="utf8")
                self.registro_tcp = ruta
        self.recibidas = {}
        self.instancias_cerradas = {p: deque(maxlen=32) for p in self.puestos if p != self.puesto}

    async def abrir(self, ejecutable, wine="", nombre_blur=""):
        if self.encuentro.juego == "blur":
            from diagnostico_blur import RegistroBlur
            with contextlib.suppress(OSError):
                self.diagnostico = RegistroBlur(Path.home() / f"Nexo-Blur-{self.puesto}.log", self.bucle)
        if sys.platform == "win32":
            from adaptador_windows import AdaptadorWindows

            self.windows = AdaptadorWindows(self.puesto, self.puestos, self.perfil,
                                            self.enviar_trama, self.canal_cerrado)
            await self.windows.abrir(ejecutable)
            self.encuentro.recibir_juego = self.recibir
            return
        import fcntl

        argumentos_wine = ()
        if wine:
            original = prefijo_wine(ejecutable, wine)
            raw = "1" if self.perfil.get("raw_wine") else "0"
            argumentos_wine = (str(original), str(ejecutable.relative_to(original)), wine, raw, nombre_blur)
            self.ruta_registro = estado_nexo() / f"wine-{ejecutable.stem}-{self.puesto}.log"
        registro = archivo_sala(ejecutable)
        registro.parent.mkdir(parents=True, exist_ok=True)
        self.bloqueo_sala = registro.with_suffix(".lock").open("a")
        try:
            fcntl.flock(self.bloqueo_sala, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            self.bloqueo_sala.close()
            self.bloqueo_sala = None
            raise OSError("Ya hay una sala de Nexo-LAN abierta para este ejecutable.") from error
        padre, hijo = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.canal = padre
        padre.setblocking(False)
        try:
            self.proceso = await asyncio.create_subprocess_exec(
                "unshare", "--map-current-user", "--keep-caps", "--net",
                sys.executable, "-B", str(Path(__file__).resolve()),
                str(hijo.fileno()), self.puesto, self.puestos, *argumentos_wine,
                pass_fds=(hijo.fileno(),), stdout=asyncio.subprocess.DEVNULL)
        finally:
            hijo.close()
        try:
            respuesta = await asyncio.wait_for(self.bucle.sock_recv(padre, 2048), 60)
        except ConnectionResetError as error:
            registro = f" Revisa {self.ruta_registro}." if self.ruta_registro else ""
            raise OSError(f"El adaptador se cerró antes de quedar listo.{registro}") from error
        if respuesta != b"LISTO":
            detalle = respuesta.removeprefix(ERROR_ADAPTADOR).decode("utf-8", errors="replace")
            raise OSError(detalle or "No se pudo abrir la red del juego.")
        pid = self.proceso.pid
        datos = {"pid": pid, "red": datos_red(pid), "puesto": self.puesto}
        with tempfile.NamedTemporaryFile(mode="w", dir=registro.parent, delete=False) as archivo:
            temporal = Path(archivo.name)
            json.dump(datos, archivo)
        try:
            temporal.replace(registro)
        finally:
            temporal.unlink(missing_ok=True)
        self.registro_sala = registro
        self.encuentro.recibir_juego = self.recibir
        self.bucle.add_reader(padre, self.enviar)

    async def esperar_ventana(self, ejecutable):
        if self.windows:
            return await self.windows.esperar_ventana()
        wmctrl = shutil.which("wmctrl")
        if not wmctrl or not os.environ.get("DISPLAY"):
            return False
        red = datos_red(self.proceso.pid)["net"]
        nombre = ejecutable.name.casefold()
        limite = self.bucle.time() + 90
        while not self.encuentro.finalizada.is_set() and self.proceso.returncode is None and self.bucle.time() < limite:
            consulta = await asyncio.create_subprocess_exec(
                wmctrl, "-lp", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            salida, _ = await consulta.communicate()
            if consulta.returncode:
                return False
            for linea in salida.decode(errors="replace").splitlines():
                campos = linea.split(maxsplit=4)
                if len(campos) != 5:
                    continue
                try:
                    proceso = Path("/proc") / str(int(campos[2]))
                    if os.readlink(proceso / "ns/net") != red:
                        continue
                    if proceso_juego(proceso, nombre):
                        return True
                    if campos[4].startswith(f"Nexo-LAN-{self.puesto}"):
                        for candidato in Path("/proc").glob("[0-9]*/comm"):
                            with contextlib.suppress(OSError):
                                if (proceso_juego(candidato.parent, nombre)
                                        and os.readlink(candidato.parent / "ns/net") == red):
                                    return True
                except (OSError, ValueError):
                    continue
            await asyncio.sleep(0.4)
        if self.proceso.returncode is not None or self.detalle_cierre:
            raise OSError(self.detalle_cierre or "El juego se cerró antes de mostrar su ventana.")
        return False

    def enviar(self):
        try:
            trama = self.canal.recv(2048)
        except BlockingIOError:
            return
        except ConnectionResetError:
            trama = b""
        if trama.startswith(ERROR_ADAPTADOR):
            self.detalle_cierre = trama[len(ERROR_ADAPTADOR):].decode("utf-8", errors="replace").strip()
            trama = b""
        if not trama:
            self.canal_cerrado()
            return
        self.enviar_trama(trama)

    def registrar_tcp(self, trama, sentido):
        if not self.registro_tcp or self.eventos_tcp >= 60 or trama[23] != 6:
            return
        inicio = 14 + (trama[14] & 15) * 4
        if len(trama) < inicio + 20 or 9900 not in struct.unpack_from("!HH", trama, inicio):
            return
        banderas = trama[inicio + 13]
        datos = 14 + struct.unpack_from("!H", trama, 16)[0] - inicio - (trama[inicio + 12] >> 4) * 4
        if not (banderas & 7 or datos > 0):
            return
        self.eventos_tcp += 1
        with contextlib.suppress(OSError):
            with self.registro_tcp.open("a", encoding="utf8") as archivo:
                print(f"{sentido} flags={banderas:02x} bytes={datos}", file=archivo)

    def enviar_trama(self, trama):
        destinos = destinos_trama(trama, self.puesto, self.puestos, self.perfil)
        if not destinos:
            if self.diagnostico:
                self.diagnostico.anotar("filtrado", trama)
            return
        self.registrar_tcp(trama, "Salida TAP")
        self.secuencia += 1
        cuerpo = self.puesto.encode() + self.instancia + struct.pack("!Q", self.secuencia) + trama
        paquete = MARCA + hmac.digest(self.clave, cuerpo, "sha256")[:16] + cuerpo
        ahora = self.bucle.time()
        for puesto in destinos:
            rutas = self.encuentro.rutas.get(puesto, ())
            if not rutas:
                if self.diagnostico and puesto in self.encuentro.rutas:
                    self.diagnostico.anotar("sin_ruta", trama, puesto)
                continue
            ruta = max(rutas, key=lambda p: self.encuentro.vistos.get(p, 0), default=None)
            if ruta is not None and ahora - self.encuentro.vistos.get(ruta, 0) < 5:
                self.encuentro.udp.sendto(paquete, ruta)
                if self.diagnostico:
                    self.diagnostico.anotar("envio", trama, puesto, "directa", self.secuencia)
            elif self.permite_relevo and self.encuentro.invitacion.startswith("n2/"):
                cabecera = MARCA_RELEVO + self.encuentro.codigo.encode() + puesto.encode()
                self.encuentro.udp.sendto(cabecera + paquete, self.encuentro.servidor)
                if self.diagnostico:
                    self.diagnostico.anotar("envio", trama, puesto, "relevo", self.secuencia)

    def recibir(self, paquete, origen):
        if origen == self.encuentro.servidor and not self.permite_relevo:
            return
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

        self.registrar_tcp(trama, "Entrada puente")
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
            if self.diagnostico:
                self.diagnostico.anotar("tardio" if diferencia >= 128 else "duplicado", trama, puesto, "-", secuencia)
            return
        if diferencia < 0:
            vistos = (vistos << min(-diferencia, 128)) & ((1 << 128) - 1)
        self.recibidas[puesto] = instancia, max(mayor, secuencia), vistos | (1 << max(diferencia, 0))
        try:
            if self.windows:
                escrita = self.windows.escribir(trama)
            else:
                escrita = self.canal.send(trama) == len(trama)
            if self.diagnostico:
                ruta = "relevo" if origen == self.encuentro.servidor else "directa"
                self.diagnostico.anotar("entrada" if escrita else "fallo_TAP", trama, puesto, ruta, secuencia)
            if escrita and origen == self.encuentro.servidor:
                self.encuentro.ultimo_relevo = self.bucle.time()
        except BlockingIOError:
            if self.diagnostico:
                self.diagnostico.anotar("saturacion_TAP", trama, puesto, "-", secuencia)
            return
        except (ConnectionResetError, BrokenPipeError):
            self.canal_cerrado()

    def canal_cerrado(self, detalle=""):
        if detalle:
            self.detalle_cierre = detalle
        if self.canal is not None:
            self.bucle.remove_reader(self.canal)
        self.encuentro.recibir_juego = None
        self.al_cerrar()

    async def cerrar(self):
        if self.diagnostico:
            self.diagnostico.cerrar()
        self.encuentro.recibir_juego = None
        if self.windows is not None:
            await self.windows.cerrar()
            self.windows = None
            return
        if self.registro_sala is not None:
            self.registro_sala.unlink(missing_ok=True)
            self.registro_sala = None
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
        if self.bloqueo_sala is not None:
            self.bloqueo_sala.close()
            self.bloqueo_sala = None


def alias_blur(nombre, puesto):
    texto = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode()
    alias = "".join(c for c in texto if c.isalnum() or c in "._-")
    return alias[:9] if len(alias) <= 9 and alias else (alias[:7] or "Jugador") + "-" + puesto


def proton_blur(wine, destino, alias):
    # GetUserNameA devuelve una cadena fija de 9 bytes en estas compilaciones.
    relativa = Path("files/lib/wine/i386-windows/advapi32.dll")
    origen = Path(wine).resolve()
    dll = origen / relativa
    if not dll.is_file() or dll.resolve() != dll:
        return wine
    datos = dll.read_bytes()
    if hashlib.sha256(datos).hexdigest() not in {
        "230890a2178393adb20a27a476fe8c5ae5ee1a85d3d91188b11a0fec2aa16eb0",  # GE-Proton10-28
        "5a8f19dc2e2c7e847b6820fac0770beb5b555e22ce8c6a6a5ed34abe3926dff7",  # GE-Proton11-19 x86_64
    }:
        return wine
    subprocess.run(("cp", "-a", "--reflink=auto", str(origen), str(destino)),
                   check=True, capture_output=True, text=True)
    copia = destino / relativa
    copia.unlink()
    copia.write_bytes(datos.replace(b"steamuser\0", alias.encode("ascii").ljust(10, b"\0"), 1))
    return str(destino)


@contextlib.contextmanager
def abrir_wine(puesto, original="", ejecutable="", wine="", raw="0", nombre_blur=""):
    if not wine:
        yield None
        return

    with contextlib.ExitStack() as pila:
        carpeta = pila.enter_context(tempfile.TemporaryDirectory(prefix="partida-", dir=estado_nexo()))
        prefijo = Path(carpeta)
        subprocess.run(("cp", "-a", "--reflink=auto", original + "/.", carpeta),
                       check=True, capture_output=True, text=True)
        archivo = prefijo / ejecutable
        entorno = {**os.environ, "WINEPREFIX": str(prefijo),
                   "WINEDEBUG": os.environ.get("NEXO_WINEDEBUG", "-all,err+all")}
        proton = Path(wine).is_dir()
        estado_alias = ""
        if proton and nombre_blur and archivo.name.lower() == "blur.exe":
            temporal = pila.enter_context(tempfile.TemporaryDirectory(prefix="blur-", dir=estado_nexo()))
            personalizado = proton_blur(wine, Path(temporal) / "Proton", alias_blur(nombre_blur, puesto))
            estado_alias = "aplicado" if personalizado != wine else "Proton incompatible"
            wine = personalizado
        proton_lan = proton and raw == "1" and puesto != "A"
        if proton:
            servidor = Path(wine) / "files/bin/wineserver"
            if not servidor.is_file():
                servidor = Path(wine) / "dist/bin/wineserver"
        else:
            servidor = Path(wine).with_name("wineserver")
        if proton_lan:
            # El contenedor de Steam no admite las capacidades heredadas que
            # necesita el invitado de Most Wanted para sus sockets raw.
            enlace = prefijo / "pfx"
            if enlace.is_symlink():
                enlace.unlink()
            enlace.symlink_to(".", target_is_directory=True)
            steam = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "Steam"
            alternativo = Path.home() / ".steam/root"
            if not steam.is_dir() and alternativo.is_dir():
                steam = alternativo
            entorno.update(STEAM_COMPAT_DATA_PATH=carpeta, STEAM_COMPAT_CLIENT_INSTALL_PATH=str(steam),
                           STEAM_COMPAT_INSTALL_PATH=str(archivo.parent), SteamAppId="0", SteamGameId="0")
            binario = str(Path(wine) / "proton")
            comando = (binario, "waitforexitandrun", str(archivo))
        elif proton:
            umu = localizar_umu()
            entorno.update(PROTONPATH=wine, GAMEID="umu-default", WINEARCH="win64",
                           PROTON_VERB="waitforexitandrun", UMU_RUNTIME_UPDATE="0")
            comando = (umu, str(archivo))
        else:
            comando = (wine, "explorer", f"/desktop=Nexo-LAN-{puesto},960x540", archivo.name)
        # El adaptador conserva sus permisos en el espacio de red. Wine y el
        # contenedor de Proton no necesitan administrar la interfaz. Algunos
        # juegos con Wine nativo sí abren sockets raw dentro de ese espacio.
        sin_capacidades = ("setpriv", "--inh-caps=-all", "--ambient-caps=-all", "--")
        permite_raw = raw == "1" and (not proton or proton_lan)
        permisos = ("setpriv", "--inh-caps=-all,+net_raw", "--ambient-caps=-all,+net_raw", "--") if (
            permite_raw) else sin_capacidades
        ruta = estado_nexo() / f"wine-{archivo.stem}-{puesto}.log"
        with ruta.open("wb", buffering=0) as registro:
            juego = subprocess.Popen((*permisos, *comando), cwd=archivo.parent, env=entorno,
                                     stdout=registro, stderr=subprocess.STDOUT, start_new_session=True)
            registro.write(f"Nexo-LAN: {archivo.name} iniciado con {wine}.\n".encode())
            if estado_alias:
                registro.write(f"Nexo-LAN: alias de Discord {estado_alias}.\n".encode())
            if proton_lan:
                registro.write(b"Nexo-LAN: Proton directo con sockets raw en la red de la sala.\n")
            try:
                yield juego
            finally:
                # Finaliza el wineserver del prefijo temporal antes de borrarlo.
                # Abrir otro UMU puede quedar bloqueado por el lanzador activo.
                for opcion in ("-k", "-w"):
                    with contextlib.suppress(OSError, subprocess.SubprocessError):
                        subprocess.run((*sin_capacidades, servidor, opcion), env=entorno,
                                       timeout=2, check=False, stdout=registro, stderr=subprocess.STDOUT)
                try:
                    codigo = juego.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(juego.pid, signal.SIGKILL)
                    codigo = juego.wait()
                registro.write(f"\nNexo-LAN: Wine terminó con código {codigo}.\n".encode())


def ejecutar_adaptador(canal, puesto, puestos, *argumentos_wine):
    ejecutar_ip("link", "set", "lo", "up")
    direccion = socket.inet_ntoa(ip(puesto)) + "/24"
    with abrir_tap_linux(INTERFAZ, direccion, mac(puesto), MTU) as tap:
        for rival in puestos.replace(puesto, ""):
            ejecutar_ip("neigh", "replace", socket.inet_ntoa(ip(rival)), "lladdr", mac(rival).hex(":"),
                         "nud", "permanent", "dev", INTERFAZ)
        with abrir_wine(puesto, *argumentos_wine) as juego:
            canal.send(b"LISTO")
            canal.setblocking(False)
            while juego is None or juego.poll() is None:
                listos, _, _ = select.select((tap, canal), (), (), None if juego is None else 0.5)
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
                    except (ConnectionResetError, BrokenPipeError):
                        return
            return juego.returncode


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--lutris":
        try:
            sys.exit(lanzar_con_lutris(sys.argv[2], sys.argv[3:]))
        except (OSError, ValueError) as error:
            print(f"Nexo-LAN: {error}", file=sys.stderr)
            sys.exit(1)
    descriptor, *argumentos = sys.argv[1:]
    with socket.socket(fileno=int(descriptor)) as canal:
        try:
            sys.exit(ejecutar_adaptador(canal, *argumentos))
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            detalle = getattr(error, "stderr", None) or str(error)
            with contextlib.suppress(OSError):
                canal.send((ERROR_ADAPTADOR + detalle.encode())[:2048])
            sys.exit(1)
