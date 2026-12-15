"""Configuración temporal de SSSS para el adaptador TAP de Nexo-LAN."""
from contextlib import ExitStack, contextmanager
from ssss_integrado.configuracion_juego import ajustar_conectividad


@contextmanager
def ajuste_temporal(archivo):
    respaldo = archivo.with_name(archivo.name + ".antes-proxy")
    existia = archivo.exists()
    anterior = archivo.read_bytes() if existia else b""
    try:
        with respaldo.open("xb") as copia:
            copia.write(anterior)
    except FileExistsError as error:
        raise OSError(f"Hay otra sesión de SSSS o un respaldo pendiente en {respaldo}.") from error
    try:
        yield anterior
    finally:
        if existia:
            respaldo.replace(archivo)
        else:
            archivo.unlink(missing_ok=True)
            respaldo.unlink()


@contextmanager
def preparar_ssss(ejecutable, destinos):
    carpeta = ejecutable.parent / "steam_settings"
    if not carpeta.is_dir():
        raise OSError("Falta la carpeta steam_settings en la instalación de SSSS.")
    config = carpeta / "configs.main.ini"
    broadcasts = carpeta / "custom_broadcasts.txt"
    with ExitStack() as ajustes:
        contenido = ajustes.enter_context(ajuste_temporal(config))
        ajustes.enter_context(ajuste_temporal(broadcasts))
        for clave, valor in ((b"listen_port", b"47584"), (b"offline", b"0"), (b"disable_networking", b"0")):
            contenido = ajustar_conectividad(contenido, clave, valor)
        config.write_bytes(contenido)
        broadcasts.write_bytes("".join(f"{destino}:47584\n" for destino in destinos).encode("ascii"))
        yield
