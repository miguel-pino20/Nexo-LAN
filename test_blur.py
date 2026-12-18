import json
from pathlib import Path
import struct
import unittest

from coordinador_nexo import Coordinador
from puente_juego import alias_blur, DIFUSION, PUESTOS, destinos_trama, ip, mac


def paquete(puerto, destino=None):
    ethernet = (mac(destino) if destino else DIFUSION) + mac("A") + b"\x08\x00"
    ipv4 = struct.pack("!BBHHHBBH4s4s", 69, 0, 32, 0, 0, 64, 17, 0,
                       ip("A"), ip(destino) if destino else b"\xff" * 4)
    return ethernet + ipv4 + struct.pack("!HHHH", 49000, puerto, 12, 0) + b"test"


class Blur(unittest.TestCase):
    def test_alias(self):
        self.assertEqual(alias_blur("Ángel 🎮", "A"), "Angel")
        self.assertEqual(alias_blur("JugadorLargo", "B"), "Jugador-B")
        self.assertEqual(alias_blur("🎮", "A"), "Jugador-A")

    def test_perfil(self):
        catalogo = json.loads(Path(__file__).with_name("juegos.json").read_text())
        self.assertNotIn("blur", Coordinador(catalogo).juegos_relevo)
        perfil = catalogo["blur"]["trafico_lan"]
        for puerto in (3074, 50001):
            self.assertEqual(destinos_trama(paquete(puerto), "A", PUESTOS, perfil), "BCDEFGHIJKLMNOPQRST")
            self.assertEqual(destinos_trama(paquete(puerto, "T"), "A", PUESTOS, perfil), "T")
        self.assertFalse(destinos_trama(paquete(9999), "A", PUESTOS, perfil))


class CierreBlur(unittest.IsolatedAsyncioTestCase):
    async def test_cierre(self):
        from encuentro import Encuentro, MARCA_RELEVO
        from unittest.mock import Mock

        host = Encuentro("blur", True, "", 2, print)
        invitado = Encuentro("blur", False, host.invitacion, 2, print)
        host.puesto, invitado.puesto = "A", "B"
        host.udp = Mock()
        host.local = ""
        origen = ("127.0.0.1", 10001)
        destino = ("127.0.0.1", 10002)
        host.rutas = {"B": (destino,)}
        invitado.rutas = {"A": (origen,)}
        invitado.recibir(None, host.aviso_cierre, destino)
        invitado.recibir(None, host.aviso_cierre[:-1], origen)
        self.assertFalse(invitado.finalizada.is_set())
        await host.avisar_cierre()
        host.udp.sendto.assert_any_call(host.aviso_cierre, destino)
        invitado.recibir(None, host.aviso_cierre, origen)
        self.assertTrue(invitado.finalizada.is_set())
        invitado.finalizada.clear()
        invitado.recibir(None, MARCA_RELEVO + host.aviso_cierre, host.servidor)
        self.assertFalse(invitado.finalizada.is_set())


class Diagnostico(unittest.IsolatedAsyncioTestCase):
    async def test_inicio(self):
        import asyncio
        from tempfile import TemporaryDirectory
        from unittest.mock import Mock
        from diagnostico_blur import RegistroBlur, comparar
        from encuentro import Encuentro, MARCA_RELEVO
        from puente_juego import PuenteJuego

        perfil = json.loads(Path(__file__).with_name("juegos.json").read_text())["blur"]["trafico_lan"]
        a = Encuentro("blur", True, "", 2, print)
        b = Encuentro("blur", False, a.invitacion, 2, print)
        a.puesto, b.puesto = "A", "B"
        a.rutas = {"B": (("127.0.0.1", 5010),)}
        b.rutas = {"A": (("127.0.0.1", 5020),)}
        a.udp = Mock()
        with TemporaryDirectory() as carpeta:
            x, y = [PuenteJuego(e, perfil, None) for e in (a, b)]
            for puente in (x, y):
                puente.diagnostico = RegistroBlur(Path(carpeta)/puente.puesto, asyncio.get_running_loop())
            y.canal = Mock()
            y.canal.send.side_effect = len
            x.enviar_trama(paquete(3074))
            a.udp.sendto.assert_not_called()
            a.vistos[a.rutas["B"][0]] = asyncio.get_running_loop().time()
            x.enviar_trama(paquete(9999))
            x.enviar_trama(paquete(3074))
            y.recibir(a.udp.sendto.call_args.args[0], b.rutas["A"][0])
            for puente in (x, y):
                puente.diagnostico.cerrar()
            envio, entrada = [(Path(carpeta)/p).read_text() for p in "AB"]
            self.assertIn("filtrado", envio)
            self.assertNotIn("test", envio + entrada)
            resumen = comparar(envio.splitlines(), entrada.splitlines(), "B", "A")
            self.assertEqual(len(next(iter(resumen.values()))[1]), 1)

    async def test_conserva_registro_anterior(self):
        import asyncio
        from tempfile import TemporaryDirectory
        from diagnostico_blur import RegistroBlur

        with TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "Nexo-Blur-A.log"
            ruta.write_text("primera sala")
            registro = RegistroBlur(ruta, asyncio.get_running_loop())
            registro.cerrar()
            self.assertEqual(ruta.with_suffix(".anterior.log").read_text(), "primera sala")


class VentanaBlur(unittest.TestCase):
    def test_nombre_hilo_proton(self):
        from tempfile import TemporaryDirectory
        from puente_juego import proceso_juego

        with TemporaryDirectory() as carpeta:
            proceso = Path(carpeta)
            (proceso / "comm").write_text("Game Master\n")
            (proceso / "cmdline").write_bytes(b"C:\\Games\\Blur\\Blur.exe\0\0")
            self.assertTrue(proceso_juego(proceso, "blur.exe"))
            (proceso / "cmdline").write_bytes(b"otro.exe\0Blur.exe\0")
            self.assertFalse(proceso_juego(proceso, "blur.exe"))


class DirectoBlur(unittest.IsolatedAsyncioTestCase):
    async def test_puerto_movil_distinto(self):
        from encuentro import Encuentro
        from unittest.mock import Mock

        a = Encuentro("blur", True, "", 2, print)
        b = Encuentro("blur", False, a.invitacion, 2, print)
        casa = ("192.0.2.1", 3000)
        movil = ("192.0.2.2", 4000)
        nuevo = (movil[0], 5000)
        for e, puesto, rival, ip in [(a, "A", "B", movil), (b, "B", "A", casa)]:
            e.puesto = puesto
            e.udp = Mock()
            e.anunciadas = {rival: (ip,)}
            e.rutas = e.anunciadas.copy()
        b.probar_directo("A", casa)
        pregunta = b.udp.sendto.call_args.args[0]
        a.recibir(None, pregunta[:-1] + bytes([pregunta[-1] ^ 1]), nuevo)
        a.recibir(None, pregunta, ("192.0.2.3", 5000))
        a.udp.sendto.assert_not_called()
        a.recibir(None, pregunta, nuevo)
        self.assertNotIn(nuevo, a.vistos)
        for llamada in a.udp.sendto.call_args_list:
            datos, destino = llamada.args
            self.assertEqual(destino, nuevo)
            b.recibir(None, datos, casa)
        a.recibir(None, b.udp.sendto.call_args.args[0], nuevo)
        self.assertEqual(a.rutas["B"][0], nuevo)
        self.assertIn(nuevo, a.vistos)
        self.assertIn(casa, b.vistos)
