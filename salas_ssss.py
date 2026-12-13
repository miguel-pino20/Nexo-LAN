"""Invitaciones de SSSS emitidas por Nexo-LAN."""
import hashlib
import re

INVITACION = re.compile(r"(?:(?:3|4)-)?[0-9a-f]{24}")
PREFIJO = "nexo/"


def codigo_interno(invitacion):
    texto = invitacion.strip().lower()
    if not texto.startswith(PREFIJO) or not INVITACION.fullmatch(texto[len(PREFIJO):]):
        raise ValueError("Introduce un código de SSSS creado en Nexo-LAN que empiece por nexo/.")
    return texto[len(PREFIJO):]


def codigo_transporte(codigo):
    capacidad, separador, secreto = codigo.rpartition("-")
    huella = hashlib.sha256(f"nexo-lan/ssss/v1/{codigo}".encode("ascii")).hexdigest()[:24]
    return capacidad + separador + huella
