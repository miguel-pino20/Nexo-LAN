"""Identifica versiones y compilaciones de ejecutables de Windows."""

from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
import re
from struct import unpack_from


RECURSO_VERSION = re.compile(
    rb"(?s)..\x34\x00\x00\x00"
    + re.escape("VS_VERSION_INFO\0".encode("utf-16le"))
    + rb"\x00\x00\xbd\x04\xef\xfe\x00\x00\x01\x00"
)


def identificar_ejecutable(carpeta, rutas, versiones):
    base = Path(carpeta)
    for ruta in rutas:
        archivo = base
        for parte in Path(ruta).parts:
            if not archivo.is_dir():
                break
            archivo = next((p for p in archivo.iterdir() if p.name.casefold() == parte.casefold()), archivo / parte)
        else:
            if archivo.is_file():
                break
    else:
        raise FileNotFoundError(rutas[0])

    datos = archivo.read_bytes()
    huella = hashlib.sha256(datos).hexdigest()
    if huella in versiones:
        return versiones[huella], huella

    version = RECURSO_VERSION.search(datos)
    if version and version.end() + 44 <= len(datos):
        archivo_ms, archivo_ls, producto_ms, producto_ls = unpack_from("<4I", datos, version.end())
        for alta, baja in ((producto_ms, producto_ls), (archivo_ms, archivo_ls)):
            if alta or baja:
                numeros = [alta >> 16, alta & 65535, baja >> 16, baja & 65535]
                while len(numeros) > 2 and numeros[-1] == 0:
                    numeros.pop()
                return ".".join(map(str, numeros)), huella

    if len(datos) >= 64 and datos.startswith(b"MZ"):
        cabecera = unpack_from("<I", datos, 60)[0]
        if cabecera + 12 <= len(datos) and datos[cabecera:cabecera + 4] == b"PE\0\0":
            fecha = unpack_from("<I", datos, cabecera + 8)[0]
            if fecha:
                dia = (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=fecha)).date().isoformat()
                return f"Compilación del {dia} · {huella[:12]}", huella
    return "Versión desconocida", huella
