"""Identifica versiones y compilaciones de ejecutables de Windows."""

from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
import re
from struct import error as ErrorBinario, unpack_from


RECURSO_VERSION = re.compile(
    rb"(?s)..\x34\x00\x00\x00"
    + re.escape("VS_VERSION_INFO\0".encode("utf-16le"))
    + rb"\x00\x00\xbd\x04\xef\xfe\x00\x00\x01\x00"
)


def recurso_version(datos, cabecera):
    """Lee RT_VERSION del directorio PE y evita metadatos de binarios incrustados."""
    opcional = cabecera + 24
    secciones = unpack_from("<H", datos, cabecera + 6)[0]
    tamano_opcional = unpack_from("<H", datos, cabecera + 20)[0]
    directorios = {0x10B: 96, 0x20B: 112}.get(unpack_from("<H", datos, opcional)[0])
    if directorios is None or directorios + 24 > tamano_opcional:
        return b""
    if unpack_from("<I", datos, opcional + directorios - 4)[0] < 3:
        return b""
    rva, tamano = unpack_from("<II", datos, opcional + directorios + 16)
    if not rva or tamano < 16:
        return b""
    tabla = opcional + tamano_opcional
    rangos = [unpack_from("<III", datos, tabla + indice * 40 + 12) for indice in range(secciones)]

    def leer(direccion, longitud):
        for virtual, disponible, archivo in rangos:
            desplazamiento = direccion - virtual
            if 0 <= desplazamiento and desplazamiento + longitud <= disponible:
                inicio = archivo + desplazamiento
                if inicio + longitud <= len(datos):
                    return datos[inicio:inicio + longitud]
        raise ErrorBinario("Dirección PE fuera del archivo")

    recursos = leer(rva, tamano)

    def entradas(indice):
        nombres, ids = unpack_from("<HH", recursos, indice + 12)
        for posicion in range(indice + 16, indice + 16 + 8 * (nombres + ids), 8):
            yield unpack_from("<II", recursos, posicion)

    subdirectorio = 0x80000000
    for tipo, nombres in entradas(0):
        if tipo != 16 or not nombres & subdirectorio:
            continue
        for _, idiomas in entradas(nombres & ~subdirectorio):
            if not idiomas & subdirectorio:
                continue
            for _, entrada in entradas(idiomas & ~subdirectorio):
                if not entrada & subdirectorio:
                    direccion, longitud = unpack_from("<II", recursos, entrada)
                    contenido = leer(direccion, longitud)
                    if RECURSO_VERSION.match(contenido):
                        return contenido
    return b""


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

    if len(datos) >= 64 and datos.startswith(b"MZ"):
        cabecera = unpack_from("<I", datos, 60)[0]
        if cabecera + 12 <= len(datos) and datos[cabecera:cabecera + 4] == b"PE\0\0":
            try:
                recurso = recurso_version(datos, cabecera)
            except ErrorBinario:
                recurso = b""
            version = RECURSO_VERSION.match(recurso)
            if version and version.end() + 44 <= len(recurso):
                archivo_ms, archivo_ls, producto_ms, producto_ls = unpack_from("<4I", recurso, version.end())
                for alta, baja in ((producto_ms, producto_ls), (archivo_ms, archivo_ls)):
                    if alta or baja:
                        numeros = [alta >> 16, alta & 65535, baja >> 16, baja & 65535]
                        while len(numeros) > 2 and numeros[-1] == 0:
                            numeros.pop()
                        return ".".join(map(str, numeros)), huella
            fecha = unpack_from("<I", datos, cabecera + 8)[0]
            if fecha:
                dia = (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=fecha)).date().isoformat()
                return f"Compilación del {dia} · {huella[:12]}", huella
    return "Versión desconocida", huella
