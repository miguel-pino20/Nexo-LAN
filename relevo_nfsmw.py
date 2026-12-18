"""Prueba de acceso TCP a la sala local del anfitrión Windows."""
import asyncio
import contextlib
from pathlib import Path
import subprocess


def escucha(tabla, pid):
    for linea in tabla.splitlines():
        campos = linea.split()
        if (len(campos) == 5 and campos[0] == "TCP" and campos[4] == str(pid)
                and campos[2] == "0.0.0.0:0" and campos[1].endswith(":9900")):
            return campos[1].split(":")[0]


def consultar(pid):
    tabla = subprocess.check_output(
        ["netstat.exe", "-ano", "-p", "tcp"], timeout=5,
        creationflags=subprocess.CREATE_NO_WINDOW)
    return escucha(tabla.decode("ascii", "replace"), pid)


async def copiar(lector, escritor, sentido, informar, direccion):
    total = 0
    cola = b""
    encontrada = False
    while bloque := await lector.read(65536):
        escritor.write(bloque)
        await escritor.drain()
        if not total:
            informar(f"{sentido}: primer bloque de {len(bloque)} bytes")
        total += len(bloque)
        if not encontrada and direccion:
            datos = cola + bloque
            if direccion in datos:
                informar(f"{sentido}: aparece la IP fisica en texto")
                encontrada = True
            cola = datos[-len(direccion):]
    return sentido, total


async def conectar(lector, cliente, destino, puerto, informar):
    juego = None
    tareas = []
    try:
        respuesta, juego = await asyncio.wait_for(asyncio.open_connection(destino, puerto), 4)
        informar("Conectado a speed.exe")
        tareas = [asyncio.create_task(copiar(lector, juego, "cliente -> juego", informar, None)),
                  asyncio.create_task(copiar(respuesta, cliente, "juego -> cliente", informar, destino.encode()))]
        listas, _ = await asyncio.wait(tareas, return_when=asyncio.FIRST_COMPLETED)
        for tarea in listas:
            sentido, total = tarea.result()
            informar(f"Fin de lectura {sentido}: {total} bytes")
    except (OSError, asyncio.TimeoutError) as error:
        informar(f"Error TCP: {error}")
    finally:
        cliente.close()
        if juego:
            juego.close()
        for tarea in tareas:
            tarea.cancel()
        await asyncio.gather(*tareas, return_exceptions=True)


async def iniciar(proceso, permitidos):
    ruta = Path.home() / "Nexo-9900.txt"
    tap = "10.79.4.1"
    sesiones = set()

    def informar(texto):
        with contextlib.suppress(OSError):
            with ruta.open("a", encoding="utf8") as archivo:
                print(texto, file=archivo)

    async def aceptar(lector, cliente):
        origen = cliente.get_extra_info("peername")[0]
        if origen not in permitidos or len(sesiones) >= 32 or proceso.returncode is not None:
            cliente.close()
            return
        tarea = asyncio.current_task()
        sesiones.add(tarea)
        try:
            puerto = cliente.get_extra_info("peername")[1]
            def registrar(texto):
                informar(f"[{origen}:{puerto}] {texto}")
            registrar("Entrada")
            if await asyncio.to_thread(consultar, proceso.pid) == destino:
                await conectar(lector, cliente, destino, 9900, registrar)
            else:
                registrar("speed.exe ya no escucha en el destino")
        except (OSError, subprocess.SubprocessError) as error:
            informar(str(error))
        finally:
            cliente.close()
            sesiones.discard(tarea)

    try:
        ruta.write_text("Esperando a speed.exe en TCP 9900\n", encoding="utf8")
        while proceso.returncode is None:
            destino = await asyncio.to_thread(consultar, proceso.pid)
            if destino:
                informar(f"speed.exe escucha en {destino}:9900")
                if destino in (tap, "0.0.0.0"):
                    informar("El juego ya escucha en TAP")
                    return
                async with await asyncio.start_server(aceptar, tap, 9900):
                    informar(f"Listo: {tap}:9900 -> {destino}:9900")
                    await proceso.wait()
                return
            await asyncio.sleep(1)
    except (OSError, subprocess.SubprocessError) as error:
        informar(str(error))
    finally:
        for tarea in sesiones:
            tarea.cancel()
        await asyncio.gather(*sesiones, return_exceptions=True)
