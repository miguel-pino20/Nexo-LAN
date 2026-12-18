"""Cliente del encuentro UDP de salas abiertas de Auxiliar-SSSS."""
import asyncio
import hashlib
import hmac
import json
from ipaddress import IPv4Address
import re
import secrets
import socket

from conector import Descubrimiento
from nat_pmp import Reserva

COORDINADOR = ("207.180.228.141", 47601)
MARCA_RELEVO = b"NEXO-R1 "


def direccion(texto):
    ip, puerto = texto.split(":")
    numero = int(puerto)
    if not 1 <= numero <= 65535:
        raise ValueError("Puerto inválido")
    return str(IPv4Address(ip)), numero


class Encuentro:
    def __init__(self, juego, anfitrion, invitacion, cupo, informar):
        self.juego = juego
        self.anfitrion = anfitrion
        self.nombre_publico = ""
        if anfitrion:
            invitacion = f"n2/{juego}/{cupo}/{secrets.token_hex(12)}"
        partes = invitacion.strip().split("/")
        self.dedicado = partes[0] in ("n1", "n2")
        puerto = {"n1": 47602, "n2": 47603}.get(partes[0], COORDINADOR[1])
        self.servidor = COORDINADOR[0], puerto
        if partes[0] == "n2" and len(partes) == 4 and partes[2].isdigit():
            self.cupo = int(partes[2])
            prefijo, secreto = partes[1], partes[3]
        elif len(partes) == 2 or (len(partes) == 3 and partes[0] == "n1"):
            prefijo, secreto = partes[-2:]
            self.cupo = cupo if self.dedicado else min(4, cupo)
        else:
            raise ValueError("Código de sala inválido.")
        if prefijo != juego or not re.fullmatch(r"[0-9a-f]{24}", secreto) or not 1 <= self.cupo <= cupo:
            raise ValueError("Introduce el código completo del juego seleccionado.")
        self.invitacion = invitacion.strip()
        self.codigo = hashlib.sha256(self.invitacion.encode()).hexdigest()[:24]
        secreto = bytes.fromhex(secreto)
        self.sonda = b"NEXO " + hmac.digest(secreto, b"encuentro", "sha256")
        self.clave_juego = hmac.digest(secreto, b"adaptador/" + self.invitacion.encode(), "sha256")
        # El relevo identifica al emisor por el puesto tras la etiqueta de 16 bytes.
        self.aviso_cierre = b"NEXO-LAN3" + hmac.digest(self.clave_juego, b"cerrar-sala", "sha256")[:16] + b"A"
        self.finalizada = asyncio.Event()
        self.informar = informar
        self.participantes = None
        self.rutas = {}
        self.vistos = {}
        self.udp = self.tarea = None
        self.llena = False
        self.puesto = None
        self.asignado = asyncio.Event()
        self.recibir_juego = None
        self.ultimo_relevo = None

        self.reserva = None
        self.anunciadas = {}
        self.sondas = {}
        self.rtt = {}

    async def abrir(self, reservar_udp=False):
        bucle = asyncio.get_running_loop()
        self.ultima = bucle.time()
        self.udp, _ = await bucle.create_datagram_endpoint(
            lambda: Descubrimiento(self.recibir), local_addr=("0.0.0.0", 0))
        if reservar_udp and self.juego == "blur":
            self.informar("Comprobando NAT-PMP…")
            self.reserva = Reserva(self.udp.get_extra_info("sockname")[1])
            await asyncio.to_thread(self.reserva.iniciar)
        self.local = ""
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as consulta:
                consulta.connect(self.servidor)
                ip = consulta.getsockname()[0]
                puerto = self.udp.get_extra_info("sockname")[1]
                self.local = f" {ip}:{puerto}"
        except OSError:
            pass
        self.tarea = bucle.create_task(self.actualizar())
        self.informar("Contactando con Jellymangel…")

    def enviar(self, accion):
        mensaje = f"S {self.codigo} {accion} {self.cupo}{self.local}"
        if self.dedicado:
            mensaje = f"N1 {self.juego} {self.codigo} {accion} {self.cupo}"
        self.udp.sendto(mensaje.encode(), self.servidor)
        if accion == "H" and self.nombre_publico:
            anuncio = json.dumps([self.invitacion, self.nombre_publico]).encode()
            self.udp.sendto(b"PUBLICAR " + anuncio, self.servidor)

    def mensaje_directo(self, tipo, destino, nonce):
        cuerpo = tipo + self.puesto.encode() + destino.encode() + nonce
        return b"BLUR1" + cuerpo + hmac.digest(self.clave_juego, cuerpo, "sha256")[:16]

    def probar_directo(self, puesto, ruta):
        nonce = secrets.token_bytes(8)
        self.sondas[nonce] = puesto, asyncio.get_running_loop().time()
        self.udp.sendto(self.mensaje_directo(b"?", puesto, nonce), ruta)

    def recibir_directo(self, datos, origen, ahora):
        if len(datos) != 32 or not self.puesto:
            return
        cuerpo = datos[5:16]
        puesto = chr(cuerpo[1])
        if (chr(cuerpo[2]) != self.puesto
                or not any(ip == origen[0] for ip, _ in self.anunciadas.get(puesto, ()))
                or not hmac.compare_digest(datos[16:], hmac.digest(self.clave_juego, cuerpo, "sha256")[:16])):
            return
        nonce = cuerpo[3:]
        if cuerpo[:1] == b"?":
            self.udp.sendto(self.mensaje_directo(b"!", puesto, nonce), origen)
            # La red móvil puede asignar un puerto distinto para cada destino.
            if origen not in self.rutas[puesto]:
                self.probar_directo(puesto, origen)
        elif cuerpo[:1] == b"!":
            rival, inicio = self.sondas.pop(nonce, (None, 0))
            if rival != puesto or ahora - inicio > 4:
                return
            self.vistos[origen] = ahora
            self.rtt[puesto] = round((ahora - inicio) * 1000)
            self.rutas[puesto] = tuple(dict.fromkeys((origen, *self.anunciadas[puesto])))

    async def actualizar(self):
        while not self.llena:
            self.enviar("H" if self.anfitrion else "I")
            ahora = asyncio.get_running_loop().time()
            self.sondas = {n: v for n, v in self.sondas.items() if ahora - v[1] < 4}
            for puesto, destinos in self.rutas.items():
                for destino in destinos:
                    if self.juego == "blur":
                        self.probar_directo(puesto, destino)
                    else:
                        self.udp.sendto(self.sonda, destino)
            if asyncio.get_running_loop().time() - self.ultima > 8:
                self.participantes = None
                self.informar("Sin confirmación de Jellymangel. Reintentando…")
            await asyncio.sleep(1)

    def recibir(self, transporte, datos, origen):
        ahora = asyncio.get_running_loop().time()
        if self.juego == "blur" and not self.anfitrion and self.puesto:
            directo = origen in self.rutas.get("A", ()) and datos == self.aviso_cierre
            if directo:
                self.finalizada.set()
                return
        if origen != self.servidor:
            if self.juego == "blur" and datos.startswith(b"BLUR1"):
                self.recibir_directo(datos, origen, ahora)
            elif self.juego != "blur" and hmac.compare_digest(datos, self.sonda) and any(origen in r for r in self.rutas.values()):
                self.vistos[origen] = ahora
            elif self.recibir_juego is not None:
                self.recibir_juego(datos, origen)
            return
        if datos.startswith(MARCA_RELEVO):
            if self.juego == "blur":
                return
            if self.recibir_juego is not None:
                self.recibir_juego(datos[len(MARCA_RELEVO):], origen)
            return
        if datos == f"F {self.codigo}".encode():
            self.llena = True
            self.asignado.set()
            self.informar("La sala está llena. Pulsa Salir de la sala para volver.")
            return
        try:
            partes = datos.decode("ascii").split()
            puestos = "ABCDEFGHIJKLMNOPQRST"[:self.cupo]
            if (len(partes) != 3 + self.cupo or partes[:2] != ["R", self.codigo]
                    or partes[2] not in tuple(puestos)):
                return
            rutas = {p: tuple(map(direccion, valor.split(","))) for p, valor in zip(puestos, partes[3:])
                     if p != partes[2] and valor != "-"}
        except ValueError:
            return
        self.participantes = 1 + len(rutas)
        self.puesto = partes[2]
        self.asignado.set()
        if self.juego == "blur":
            anteriores = self.anunciadas
            self.anunciadas = rutas.copy()
            for p, destinos in self.anunciadas.items():
                if anteriores.get(p) == destinos:
                    rutas[p] = self.rutas[p]
                else:
                    for destino in destinos:
                        self.probar_directo(p, destino)
        self.rutas = rutas
        self.ultima = ahora
        self.vistos = {ip: t for ip, t in self.vistos.items() if ahora - t < 5}
        directos = sum(any(ip in self.vistos for ip in ruta) for ruta in rutas.values())
        relevo = " · tráfico reenviado por Jellymangel" if (
            self.ultimo_relevo is not None and ahora - self.ultimo_relevo < 8) else ""
        if self.juego == "blur" and rutas:
            if directos < len(rutas):
                relevo = " · Falta conexión directa"
            elif len(rutas) == 1 and next(iter(rutas)) in self.rtt:
                relevo = f" · {self.rtt[next(iter(rutas))]} ms"
        nat = f" · {self.reserva.estado}" if self.reserva else ""
        pares = "1 par" if directos == 1 else f"{directos} pares"
        self.informar(f"Jellymangel · {1 + len(rutas)}/{self.cupo} participantes · "
                      f"{pares} con UDP directo{relevo}{nat}")

    async def avisar_cierre(self):
        if self.juego != "blur" or not self.anfitrion or not self.udp or self.puesto != "A":
            return
        self.enviar("H")  # Incluir a quien acaba de unirse antes del siguiente sondeo.
        for _ in range(3):
            for puesto, rutas in self.rutas.items():
                for ruta in rutas:
                    self.udp.sendto(self.aviso_cierre, ruta)
            await asyncio.sleep(0.1)

    async def cerrar_sala(self):
        try:
            if self.reserva:
                await asyncio.to_thread(self.reserva.cerrar)
        finally:
            self.cerrar()

    def cerrar(self):
        if self.tarea:
            self.tarea.cancel()
        if self.udp:
            try:
                self.enviar("X")
            finally:
                self.udp.close()
