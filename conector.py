"""Descubrimiento IPv4 y presencia de jugadores en la red local."""
import asyncio
import json
import secrets
import socket
import time

PUERTO = 47961
BUSCAR = b"NEXO-LAN/1?"
RESPUESTA = b"NEXO-LAN/1 "


def paquete(datos):
    return json.dumps(datos, ensure_ascii=False).encode() + b"\n"


def nombre_valido(valor):
    return isinstance(valor, str) and 0 < len(valor.strip()) <= 40 and valor.isprintable()


class Descubrimiento(asyncio.DatagramProtocol):
    def __init__(self, recibir):
        self.recibir = recibir

    def connection_made(self, transporte):
        self.transporte = transporte

    def datagram_received(self, datos, origen):
        self.recibir(self.transporte, datos, origen)


class Sala:
    def __init__(self, juego, anfitrion, puerto_juego=None, max_jugadores=16):
        if puerto_juego is not None and (type(puerto_juego) != int or not 1 <= puerto_juego <= 65535):
            raise ValueError("El puerto del juego debe estar entre 1 y 65535.")
        if type(max_jugadores) != int or not 1 <= max_jugadores <= 16:
            raise ValueError("El cupo debe estar entre 1 y 16 jugadores.")
        self.puerto_juego = puerto_juego
        self.max_jugadores = max_jugadores
        self.juego = juego
        self.anfitrion = anfitrion
        self.id = secrets.token_hex(12)
        self.miembros = {}
        self.conexiones = set()
        self.udp = self.tcp = None

    def jugadores(self):
        return [self.anfitrion, *self.miembros.values()]

    async def abrir(self):
        self.tcp = await asyncio.start_server(self.admitir, "0.0.0.0", 0, limit=2048)
        try:
            self.udp, _ = await asyncio.get_running_loop().create_datagram_endpoint(
                lambda: Descubrimiento(self.anunciar), local_addr=("0.0.0.0", PUERTO))
        except BaseException:
            await self.cerrar()
            raise

    def anunciar(self, transporte, datos, origen):
        if datos == BUSCAR:
            anuncio = [self.id, self.juego, self.anfitrion, len(self.jugadores()),
                       self.tcp.sockets[0].getsockname()[1]]
            if self.puerto_juego is not None or self.max_jugadores != 16:
                anuncio.extend([self.puerto_juego, self.max_jugadores])
            transporte.sendto(RESPUESTA + paquete(anuncio), origen)

    def notificar(self):
        for escritor in self.miembros:
            escritor.write(paquete(self.jugadores()))

    async def admitir(self, lector, escritor):
        self.conexiones.add(escritor)
        try:
            solicitud = json.loads(await asyncio.wait_for(lector.readline(), 5))
            if (not isinstance(solicitud, list) or len(solicitud) != 2
                    or solicitud[0] != self.id or not nombre_valido(solicitud[1])
                    or 1 + len(self.miembros) >= self.max_jugadores):
                return
            self.miembros[escritor] = solicitud[1]
            self.notificar()
            await lector.read(1)
        except (OSError, ValueError, TimeoutError):
            pass
        finally:
            self.conexiones.discard(escritor)
            if self.miembros.pop(escritor, None) is not None:
                self.notificar()
            escritor.close()

    async def cerrar(self):
        if self.udp:
            self.udp.close()
        if self.tcp:
            self.tcp.close()
            for escritor in list(self.conexiones):
                escritor.close()
            await self.tcp.wait_closed()


class Buscador:
    def __init__(self):
        self.salas = {}

    async def abrir(self):
        self.udp, _ = await asyncio.get_running_loop().create_datagram_endpoint(
            lambda: Descubrimiento(self.recibir), local_addr=("0.0.0.0", 0), allow_broadcast=True)

    def buscar(self):
        for ip in ("255.255.255.255", "127.0.0.1"):
            self.udp.sendto(BUSCAR, (ip, PUERTO))
        self.salas = {k: v for k, v in self.salas.items() if time.monotonic() - v[-1] < 6}

    def recibir(self, transporte, datos, origen):
        if not datos.startswith(RESPUESTA) or len(datos) > 1024:
            return
        try:
            anuncio = json.loads(datos[len(RESPUESTA):])
            if not isinstance(anuncio, list) or len(anuncio) not in (5, 7):
                return
            ident, juego, anfitrion, cantidad, puerto = anuncio[:5]
            puerto_juego, cupo = anuncio[5:] or (None, 16)
            if puerto_juego is not None and (type(puerto_juego) != int or not 1 <= puerto_juego <= 65535):
                return
            if (not nombre_valido(ident) or not nombre_valido(juego) or not nombre_valido(anfitrion)
                    or type(cantidad) != int or type(cupo) != int or not 1 <= cantidad <= cupo <= 16
                    or type(puerto) != int or not 1 <= puerto <= 65535):
                return
        except (TypeError, ValueError):
            return
        self.salas[ident] = juego, anfitrion, cantidad, origen[0], puerto, puerto_juego, cupo, time.monotonic()


async def conectar(ip, puerto, ident, nombre):
    lector, escritor = await asyncio.wait_for(asyncio.open_connection(ip, puerto, limit=4096), 5)
    try:
        escritor.write(paquete([ident, nombre]))
        respuesta = await asyncio.wait_for(lector.readline(), 5)
        if not respuesta:
            raise ValueError("La sala está llena o ya no acepta jugadores.")
        jugadores = json.loads(respuesta)
        if not isinstance(jugadores, list) or not all(map(nombre_valido, jugadores)):
            raise ValueError("La sala respondió con una lista de jugadores inválida.")
        return lector, escritor, jugadores
    except BaseException:
        escritor.close()
        raise
