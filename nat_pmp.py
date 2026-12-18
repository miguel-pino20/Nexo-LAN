"""Opt-in, session-scoped UDP lease for the desktop P2P host."""
from ipaddress import IPv4Address
from pathlib import Path
import socket
import struct
import subprocess
import sys
import threading

LIFETIME = 60


def gateway():
    routes = []
    if sys.platform == 'win32':
        output = subprocess.check_output(['route.exe', 'print', '-4'], timeout=3,
                                         creationflags=subprocess.CREATE_NO_WINDOW)
        for row in output.decode('ascii', 'ignore').splitlines():
            fields = row.split()
            if len(fields) == 5 and fields[:2] == ['0.0.0.0', '0.0.0.0']:
                routes.append((int(fields[4]), fields[2]))
    else:
        for row in Path('/proc/net/route').read_text().splitlines()[1:]:
            fields = row.split()
            if len(fields) >= 8 and fields[1] == fields[7] == '00000000' and int(fields[3], 16) & 3 == 3:
                raw = int(fields[2], 16).to_bytes(4, sys.byteorder)
                routes.append((int(fields[6]), socket.inet_ntoa(raw)))
    if not routes:
        raise OSError('No se encontró la puerta de enlace IPv4.')
    ip = IPv4Address(min(routes)[1])
    if not ip.is_private or ip.is_loopback or ip.is_unspecified or ip.is_reserved:
        raise OSError('La puerta de enlace no es un router local.')
    return str(ip)


def request(router, port, lifetime):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((router, 5351))
        data = struct.pack('!BBHHHI', 0, 1, 0, port, port if lifetime else 0, lifetime)
        for timeout in (.25, .5, 1):
            sock.settimeout(timeout)
            sock.send(data)
            try:
                reply = sock.recv(64)
            except socket.timeout:
                continue
            if len(reply) < 8 or reply[:2] != b'\x00\x81':
                raise OSError('Respuesta NAT-PMP inválida.')
            result = int.from_bytes(reply[2:4], 'big')
            if result:
                raise OSError(f'El router rechazó la solicitud ({result}).')
            if len(reply) != 16:
                raise OSError('Respuesta NAT-PMP incompleta.')
            internal, external, granted = struct.unpack('!HHI', reply[8:])
            if internal != port:
                raise OSError('El puerto confirmado no coincide.')
            return external, granted
    raise OSError('El router no respondió a NAT-PMP.')


class Reserva:
    def __init__(self, puerto):
        if not 1 <= puerto <= 65535:
            raise ValueError("Puerto UDP inválido.")
        self.puerto = puerto
        self.estado = "NAT-PMP pendiente"
        self.fin = threading.Event()
        self.hilo = None
        self.router = None
        self.concedida = False

    def renovar(self):
        externo, segundos = request(self.router, self.puerto, LIFETIME)
        self.concedida = segundos > 0
        if externo != self.puerto or not 0 < segundos <= LIFETIME:
            raise OSError("El router no concedió la reserva solicitada.")
        self.estado = f"NAT-PMP UDP {externo}"
        return segundos

    def iniciar(self):
        try:
            self.router = gateway()
            segundos = self.renovar()
        except (OSError, ValueError, subprocess.SubprocessError):
            self.estado = "NAT-PMP no disponible"
            if self.concedida:
                self.liberar()
            return
        self.hilo = threading.Thread(target=self.mantener, args=(segundos,), daemon=True)
        self.hilo.start()

    def mantener(self, segundos):
        while not self.fin.wait(segundos / 2):
            try:
                segundos = self.renovar()
            except OSError:
                self.estado = "NAT-PMP sin renovar"
                return

    def liberar(self):
        try:
            request(self.router, self.puerto, 0)
        except OSError:
            pass  # La reserva temporal caduca aunque se pierda la respuesta.
        self.concedida = False

    def cerrar(self):
        self.fin.set()
        if self.hilo:
            self.hilo.join()
        if self.concedida:
            self.liberar()
