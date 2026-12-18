import json
from pathlib import Path
import struct
import unittest

from coordinador_nexo import Coordinador
from puente_juego import DIFUSION, PUESTOS, destinos_trama, ip, mac


def paquete(puerto, destino=None):
    ethernet = (mac(destino) if destino else DIFUSION) + mac("A") + b"\x08\x00"
    ipv4 = struct.pack("!BBHHHBBH4s4s", 69, 0, 32, 0, 0, 64, 17, 0,
                       ip("A"), ip(destino) if destino else b"\xff" * 4)
    return ethernet + ipv4 + struct.pack("!HHHH", 49000, puerto, 12, 0) + b"test"


class Blur(unittest.TestCase):
    def test_perfil(self):
        catalogo = json.loads(Path(__file__).with_name("juegos.json").read_text())
        self.assertIn("blur", Coordinador(catalogo).juegos_relevo)
        perfil = catalogo["blur"]["trafico_lan"]
        for puerto in (3074, 50001):
            self.assertEqual(destinos_trama(paquete(puerto), "A", PUESTOS, perfil), "BCDEFGHIJKLMNOPQRST")
            self.assertEqual(destinos_trama(paquete(puerto, "T"), "A", PUESTOS, perfil), "T")
        self.assertFalse(destinos_trama(paquete(9999), "A", PUESTOS, perfil))
