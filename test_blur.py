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
        self.assertIn("blur", Coordinador(catalogo).juegos_relevo)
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
        self.assertTrue(invitado.finalizada.is_set())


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
            x.enviar_trama(paquete(9999))
            x.enviar_trama(paquete(3074))
            y.recibir(a.udp.sendto.call_args.args[0][len(MARCA_RELEVO) + 25:], b.servidor)
            for puente in (x, y):
                puente.diagnostico.cerrar()
            envio, entrada = [(Path(carpeta)/p).read_text() for p in "AB"]
            self.assertIn("filtrado", envio)
            self.assertNotIn("test", envio + entrada)
            resumen = comparar(envio.splitlines(), entrada.splitlines(), "B", "A")
            self.assertEqual(len(next(iter(resumen.values()))[1]), 1)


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
