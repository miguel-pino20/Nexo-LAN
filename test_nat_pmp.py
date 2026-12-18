import unittest
from unittest.mock import call, patch
from encuentro import Encuentro
from nat_pmp import Reserva


class TestNAT(unittest.IsolatedAsyncioTestCase):
    async def test_reserva_sala(self):
        sala = Encuentro("blur", True, "", 2, lambda _: None)
        sala.servidor = ("127.0.0.1", 47603)
        with patch("nat_pmp.gateway", return_value="router"), patch(
                "nat_pmp.request", side_effect=lambda r, p, t: (p, t)) as solicitud:
            await sala.abrir(reservar_udp=True)
            puerto = sala.udp.get_extra_info("sockname")[1]
            await sala.cerrar_sala()
            self.assertEqual(solicitud.call_args_list, [call("router", puerto, 60), call("router", puerto, 0)])

    async def test_sin_soporte(self):
        with patch("nat_pmp.gateway", side_effect=OSError):
            sala = Encuentro("blur", True, "", 2, lambda _: None)
            sala.servidor = ("127.0.0.1", 47603)
            await sala.abrir(reservar_udp=True)
            self.assertFalse(sala.tarea.done())
            await sala.cerrar_sala()

    def test_renovacion(self):
        reserva = Reserva(42000)
        with patch.object(reserva.fin, "wait", side_effect=[False, True]) as espera, patch(
                "nat_pmp.request", return_value=(42000, 60)) as solicitud:
            reserva.mantener(60)
            espera.assert_called_with(30)
            solicitud.assert_called_once_with(None, 42000, 60)

    async def test_invitado(self):
        host = Encuentro("blur", True, "", 2, lambda _: None)
        for activo, soporte in [(True, True), (True, False), (False, True)]:
            with self.subTest(activo=activo, soporte=soporte):
                invitado = Encuentro("blur", False, host.invitacion, 2, lambda _: None)
                invitado.servidor = ("127.0.0.1", 47603)
                with patch("nat_pmp.gateway", return_value="router"), patch(
                        "nat_pmp.request", side_effect=(lambda r, p, t: (p, t)) if soporte else OSError
                ) as solicitud:
                    await invitado.abrir(reservar_udp=activo)
                    puerto = invitado.udp.get_extra_info("sockname")[1]
                    self.assertFalse(invitado.tarea.done())
                    await invitado.cerrar_sala()
                    llamadas = [call("router", puerto, 60)] if activo else []
                    if activo and soporte:
                        llamadas.append(call("router", puerto, 0))
                    self.assertEqual(solicitud.call_args_list, llamadas)
