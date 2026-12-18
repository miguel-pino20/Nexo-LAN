import asyncio
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from adaptador_windows import AdaptadorWindows, CERRADO, mensaje, preparar_most_wanted
from coordinador_nexo import Coordinador
from encuentro import Encuentro
from puente_juego import PuenteJuego, ip, mac


class MostWanted(unittest.IsolatedAsyncioTestCase):
    def test_anfitrion(self):
        with TemporaryDirectory() as carpeta:
            cfg = Path(carpeta) / "server.cfg"
            exe = cfg.with_name("speed.exe")
            original = (b'ADDR=%%bind("159.153.253.82")\r\n'
                        b'TRUST_MATCH=%%bind("159.153.253.82")\r\n# personalizado\r\n')
            cfg.write_bytes(original)
            preparar_most_wanted(exe, "B")()
            self.assertEqual(cfg.read_bytes(), original)
            preparar_most_wanted(exe, "A")
            self.assertEqual(cfg.read_bytes(), original.replace(b"159.153.253.82", b"10.79.4.254", 1))
            # Simular reapertura tras un cierre inesperado.
            preparar_most_wanted(exe, "A")()
            self.assertEqual(cfg.read_bytes(), original)
            # Recuperar también el formato anterior que cambiaba ambos campos.
            cfg.with_name("server.cfg.antes-nexo-lan").write_bytes(original)
            cfg.write_bytes(original.replace(b"159.153.253.82", b"10.79.4.254"))
            restaurar = preparar_most_wanted(exe, "A")
            self.assertEqual(cfg.read_bytes(), original.replace(b"159.153.253.82", b"10.79.4.254", 1))
            cfg.write_bytes(b"editado")
            restaurar()
            self.assertEqual(cfg.read_bytes(), b"editado")
            self.assertEqual(cfg.with_name("server.cfg.antes-nexo-lan").read_bytes(), original)

    def test_configuracion_original(self):
        with TemporaryDirectory() as carpeta:
            cfg = Path(carpeta) / "server.cfg"
            exe = cfg.with_name("speed.exe")
            original = b'ADDR=%%bind("159.153.253.82")\r\n'
            cfg.write_bytes(original)
            preparar_most_wanted(exe, "A")
            with patch.dict("os.environ", {"NEXO_CFG_ORIGINAL": "1"}):
                preparar_most_wanted(exe, "A")
                self.assertEqual(cfg.read_bytes(), original)
                self.assertFalse(cfg.with_name("server.cfg.antes-nexo-lan").exists())

    async def test_difusion_anfitrion(self):
        entregar = Mock()
        tap = AdaptadorWindows("A", "ABC", {"difusion_udp": [9999]}, entregar, Mock())
        trama = (b"\xff" * 6 + mac("A") + b"\x08\x00" +
                 struct.pack("!BBHHHBBH", 69, 0, 28, 0, 0, 64, 17, 0) +
                 ip("A") + b"\xff" * 4 + struct.pack("!HHHH", 50000, 9999, 8, 0))
        lector = asyncio.StreamReader()
        lector.feed_data(mensaje(trama) + mensaje(CERRADO))
        lector.feed_eof()
        with TemporaryDirectory() as carpeta:
            tap.registro = Path(carpeta) / "Nexo-difusion.txt"
            tap.difusiones = 0
            await tap.leer(lector)
            self.assertEqual(tap.difusiones, 1)
            self.assertTrue(tap.registro.exists())
            entregar.assert_called_once_with(trama)

    async def test_relevo(self):
        catalogo = json.loads(Path(__file__).with_name("juegos.json").read_text(encoding="utf8"))
        juego = "nfsmw2005"
        for puestos in ("ABC", "ABCD"):
            sala = Encuentro(juego, True, "", len(puestos), print)
            direcciones = {p: ("127.0.0.1", 5000+i) for i, p in enumerate(puestos)}
            sala.puesto = "A"
            sala.rutas = {p: (d,) for p, d in direcciones.items() if p != "A"}
            with TemporaryDirectory() as carpeta, patch.object(Path, "home", return_value=Path(carpeta)):
                puente = PuenteJuego(sala, catalogo[juego]["trafico_lan"], None)
            servidor = Coordinador(catalogo)
            servidor.connection_made(Mock())
            sala.udp = Mock()
            sala.udp.sendto.side_effect = lambda datos, destino: servidor.reenviar(datos, direcciones["A"])
            with patch("coordinador_nexo.time", Mock(monotonic=lambda: 100)):
                for p, d in direcciones.items():
                    accion = "H" if p == "A" else "I"
                    servidor.datagram_received(f"N1 {juego} {sala.codigo} {accion} {sala.cupo}".encode(), d)
                servidor.transporte.reset_mock()
                for p in puestos[1:]:
                    for puerto in [9999] + [3658] * 250:
                        trama = (mac(p) + mac("A") + b"\x08\x00" +
                                 struct.pack("!BBHHHBBH", 69, 0, 28, 0, 0, 64, 17, 0) +
                                 ip("A") + ip(p) + struct.pack("!HHHH", puerto, 50000, 8, 0))
                        puente.enviar_trama(trama)
                self.assertEqual(sala.udp.sendto.call_count, 251 * (len(puestos)-1))
                destinos = [c.args[1] for c in servidor.transporte.sendto.call_args_list]
                for p in puestos[1:]:
                    self.assertEqual(destinos.count(direcciones[p]), 250)


class RelevoTCP(unittest.IsolatedAsyncioTestCase):
    def test_escucha(self):
        from relevo_nfsmw import escucha
        tabla = """TCP 10.79.4.1:9900 0.0.0.0:0 LISTENING 42
                   TCP 192.168.1.2:9900 192.168.1.2:50001 ESTABLISHED 55
                   TCP 192.168.1.2:9900 0.0.0.0:0 ESCUCHANDO 55"""
        self.assertEqual(escucha(tabla, 55), "192.168.1.2")
        self.assertIsNone(escucha(tabla, 56))

    async def test_ida_vuelta(self):
        from relevo_nfsmw import conectar
        local = "127.0.0.1"
        terminado = asyncio.Event()

        async def juego(lector, escritor):
            escritor.write((await lector.read(100)).upper())
            await escritor.drain()
            escritor.close()

        mensajes = []

        async def reenviar(lector, escritor):
            await conectar(lector, escritor, local, puerto, mensajes.append)
            terminado.set()

        async with await asyncio.start_server(juego, local, 0) as destino:
            puerto = destino.sockets[0].getsockname()[1]
            async with await asyncio.start_server(reenviar, local, 0) as entrada:
                lector, cliente = await asyncio.open_connection(local, entrada.sockets[0].getsockname()[1])
                cliente.write(b"prueba")
                self.assertEqual(await asyncio.wait_for(lector.read(100), 3), b"PRUEBA")
                cliente.close()
                await asyncio.wait_for(terminado.wait(), 3)
                self.assertIn("juego -> cliente: primer bloque de 6 bytes", mensajes)
                self.assertIn("Fin de lectura juego -> cliente: 6 bytes", mensajes)

    async def test_ip_dividida(self):
        from relevo_nfsmw import copiar
        from unittest.mock import AsyncMock
        lector = Mock(read=AsyncMock(side_effect=[b"192.168.", b"50.87", b""]))
        salida = Mock(drain=AsyncMock())
        mensajes = []
        await copiar(lector, salida, "respuesta", mensajes.append, b"192.168.50.87")
        self.assertIn("respuesta: aparece la IP fisica en texto", mensajes)
