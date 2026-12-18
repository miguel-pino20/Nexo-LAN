"""Coordinador UDP independiente de Nexo-LAN. Ejecutar junto a juegos.json."""
import asyncio
import hashlib
import json
from pathlib import Path
import re
import time

PUERTO = 47603
PUESTOS = "ABCDEFGHIJKLMNOPQRST"
MARCA_RELEVO = b"NEXO-R1 "
MARCA_JUEGO = b"NEXO-LAN3"


class Coordinador(asyncio.DatagramProtocol):
    def __init__(self, catalogo):
        self.cupos = {j: v.get("max_jugadores", 16) if isinstance(v, dict) else 16
                      for j, v in catalogo.items()}
        self.salas = {}
        self.capacidades = {}
        self.publicas = {}
        self.juegos_relevo = {
            juego for juego, datos in catalogo.items()
            if isinstance(datos, dict) and datos.get("trafico_lan")
            and datos["trafico_lan"].get("relevo", True)
        }
        self.relevos = {}

    def connection_made(self, transporte):
        self.transporte = transporte

    def datagram_received(self, datos, origen):
        if datos.startswith(MARCA_RELEVO):
            self.reenviar(datos, origen)
            return
        if datos.startswith(b"PUBLICAR ") and len(datos) <= 1024:
            try:
                invitacion, nombre = json.loads(datos[9:])
                version, juego, cupo, secreto = invitacion.split("/")
                codigo = hashlib.sha256(invitacion.encode()).hexdigest()[:24]
                clave = juego, codigo
                miembro = self.salas.get(clave, {}).get(origen)
                if (version == "n2" and miembro and miembro[0] == "A"
                        and cupo == str(self.capacidades[clave]) and re.fullmatch("[0-9a-f]{24}", secreto)
                        and isinstance(nombre, str) and nombre.isprintable() and 0 < len(nombre) <= 40):
                    self.publicas[clave] = (invitacion, nombre)
            except (TypeError, ValueError, AttributeError):
                pass
            return
        if len(datos) > 160:
            return
        try:
            marca, juego, codigo, accion, cupo = datos.decode("ascii").split()
        except ValueError:
            return
        capacidad = self.cupos.get(juego)
        if (marca != "N1" or capacidad not in range(1, len(PUESTOS) + 1) or cupo not in tuple(map(str, range(1, capacidad + 1)))
                or accion not in ("H", "I", "X") or not re.fullmatch("[0-9a-f]{24}", codigo)):
            return
        capacidad = int(cupo)
        ahora = time.monotonic()
        for clave, miembros in list(self.salas.items()):
            for ip, (_, visto) in list(miembros.items()):
                if ahora - visto > 30:
                    del miembros[ip]
                    self.relevos.get(clave, {}).pop(ip, None)
            if not any(p == "A" for p, _ in miembros.values()):
                self.borrar(clave)
        clave = juego, codigo
        if clave not in self.salas:
            if accion != "H" or len(self.salas) >= 128:
                return
            self.salas[clave] = {}
            self.capacidades[clave] = capacidad
        if self.capacidades[clave] != capacidad:
            return
        miembros = self.salas[clave]
        if accion == "X":
            anterior = miembros.pop(origen, None)
            self.relevos.get(clave, {}).pop(origen, None)
            if anterior and anterior[0] == "A":
                self.borrar(clave)
            return
        usados = {p for p, _ in miembros.values()}
        if origen in miembros:
            puesto = miembros[origen][0]
        elif accion == "H":
            if "A" in usados:
                return
            puesto = "A"
        else:
            puesto = next((p for p in PUESTOS[1:capacidad] if p not in usados), None)
            if puesto is None:
                self.transporte.sendto(f"F {codigo}".encode(), origen)
                return
        miembros[origen] = puesto, ahora
        destinos = {p: f"{ip}:{puerto}" for (ip, puerto), (p, _) in miembros.items()}
        respuesta = ["R", codigo, puesto, *(destinos.get(p, "-") for p in PUESTOS[:capacidad])]
        self.transporte.sendto(" ".join(respuesta).encode(), origen)

    def reenviar(self, datos, origen):
        inicio = len(MARCA_RELEVO)
        cuerpo = inicio + 25
        if not cuerpo + len(MARCA_JUEGO) + 17 <= len(datos) <= 1300:
            return
        paquete = datos[cuerpo:]
        if not paquete.startswith(MARCA_JUEGO):
            return
        codigo = datos[inicio:inicio + 24].decode("ascii", errors="ignore")
        destino = chr(datos[inicio + 24])
        emisor = chr(paquete[len(MARCA_JUEGO) + 16])
        if emisor == destino or destino not in PUESTOS:
            return
        ahora = time.monotonic()
        for juego in self.juegos_relevo:
            clave = juego, codigo
            miembros = self.salas.get(clave, {})
            miembro = miembros.get(origen)
            if miembro is None or miembro[0] != emisor or ahora - miembro[1] > 30:
                continue
            receptor = next((ip for ip, (p, visto) in miembros.items()
                             if p == destino and ahora - visto <= 30), None)
            if receptor is None:
                return
            limites = self.relevos.setdefault(clave, {})
            # En Most Wanted cada rival recibe su propio flujo de carrera.
            if juego == "nfsmw2005":
                limites = limites.setdefault(origen, {})
                flujo = destino
            else:
                flujo = origen
            disponibles, ultimo = limites.get(flujo, (250, ahora))
            disponibles = min(250, disponibles + (ahora - ultimo) * 400)
            if disponibles >= 1:
                limites[flujo] = disponibles - 1, ahora
                self.transporte.sendto(MARCA_RELEVO + paquete, receptor)
            return

    def borrar(self, clave):
        del self.salas[clave]
        self.capacidades.pop(clave, None)
        self.publicas.pop(clave, None)
        self.relevos.pop(clave, None)

    async def listar(self, lector, escritor):
        try:
            juego = (await asyncio.wait_for(lector.readline(), 3)).decode("ascii").strip()
            ahora = time.monotonic()
            filas = []
            for clave, (codigo, nombre) in self.publicas.items():
                miembros = self.salas[clave]
                activos = [p for p, visto in miembros.values() if ahora - visto <= 30]
                if clave[0] == juego and "A" in activos:
                    filas.append([codigo, nombre, len(activos), self.capacidades[clave]])
            escritor.write(json.dumps(filas).encode() + b"\n")
            await escritor.drain()
        except (ValueError, OSError, asyncio.TimeoutError):
            pass
        finally:
            escritor.close()


async def main():
    catalogo = json.loads(Path(__file__).with_name("juegos.json").read_text(encoding="utf8"))
    coordinador = Coordinador(catalogo)
    transporte, _ = await asyncio.get_running_loop().create_datagram_endpoint(
        lambda: coordinador, local_addr=("0.0.0.0", PUERTO))
    try:
        async with await asyncio.start_server(coordinador.listar, "0.0.0.0", PUERTO, limit=128) as servidor:
            await servidor.serve_forever()
    finally:
        transporte.close()


if __name__ == "__main__":
    asyncio.run(main())
