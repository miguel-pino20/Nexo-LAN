"""Ejecuta SSSS Online con sus propios módulos y expone sus controles al launcher."""
import json
from pathlib import Path
from queue import Empty, SimpleQueue
import sys
from threading import Thread
import tkinter as tk

from salas_ssss import PREFIJO, codigo_interno, codigo_transporte


def main():
    carpeta = Path.cwd()
    sys.path.insert(0, str(carpeta))
    from interfaz_descubrir import Ventana
    from perfil_discord import PerfilDiscord

    class Auxiliar(Ventana):
        # Consultar el directorio no requiere preparar ni restaurar archivos del juego.
        preparar = False
        sesion = None
        sesion_pendiente = None

        def vincular(self, automatico=False):
            # Nexo-LAN es el único dueño del inicio de sesión.
            self.intento_sesion = True

        def programar_configuracion(self, *args):
            if self.preparar:
                super().programar_configuracion(*args)

        def iniciar(self, jugador, sala_directorio=None):
            if jugador == "B" and sala_directorio is None:
                try:
                    self.codigo.set(codigo_interno(self.codigo.get()))
                except ValueError as error:
                    self.aviso.set(str(error))
                    return
                super().iniciar(jugador, sala_directorio)
                self.codigo.set(PREFIJO + self.codigo.get())
            else:
                super().iniciar(jugador, sala_directorio)

        def copiar_codigo(self):
            codigo = self.codigo_creado.get()
            if codigo:
                self.raiz.clipboard_clear()
                self.raiz.clipboard_append(PREFIJO + codigo)
                self.detalle.set("Código de Nexo-LAN copiado.")

        def trabajar(self, ruta, jugador, codigo):
            super().trabajar(ruta, jugador, codigo_transporte(codigo) if jugador else codigo)

        def sincronizar_sesion(self, datos):
            self.sesion_pendiente = datos
            token = datos["token"] if datos else None
            if self.desconectando_discord or token == self.sesion:
                return
            if self.perfil is not None:
                self.desconectando_discord = True
                self.comandos.put(("salir", None))
                self.controles()
                return
            if datos:
                self.mostrar_perfil(PerfilDiscord.desde_json(datos["perfil"]), token, None)
                self.sesion = token
                if self.modo.get() == "lan":
                    self.comandos.put(("pausar", None))
                self.controles()

        def leer_eventos(self):
            desconectando = self.desconectando_discord
            super().leer_eventos()
            if desconectando and not self.desconectando_discord and not self.cerrando:
                self.sesion = None
                self.sincronizar_sesion(self.sesion_pendiente)

        def preparar_si_necesario(self):
            if not self.preparar:
                self.preparar = True
                self.configurar_carpeta()

        def comando(self, accion, datos):
            if accion == "configurar":
                self.preparar_si_necesario()
            elif accion == "carpeta" and not self.campo_ruta.instate(["readonly"]):
                self.preparar = True
                if self.estado.get() in ("Partida base", "Error al instalar la partida"):
                    self.estado.set("SSSS Online" if self.modo.get() == "online" else "Red local")
                self.detalle.set("")
                self.ruta.set(datos)
            elif accion == "modo" and self.radios_modo[0].instate(["!disabled"]):
                self.modo.set(datos)
                self.cambiar_modo()
            elif accion == "partida":
                self.boton_partida.invoke()
            elif accion == "monedas":
                self.boton_monedas.invoke()
            elif accion == "restaurar":
                self.boton_restaurar.invoke()
            elif accion == "lan":
                self.activar_lan.invoke()
            elif accion == "sesion":
                self.sincronizar_sesion(datos)
            elif accion == "cerrar":
                if self.activa:
                    self.cancelar()
                self.cerrar()
            elif accion == "salir":
                self.detener.invoke()
            elif accion == "seleccionar":
                self.tabla.selection_set(datos if datos in self.salas else ())
                self.controles()
            elif accion in ("crear", "codigo", "entrar"):
                self.preparar_si_necesario()
                if accion == "crear":
                    capacidad, publica = datos
                    if not self.sala_heredada:
                        self.capacidad.set(str(capacidad))
                        self.publicar_sala.set(publica)
                    self.crear.invoke()
                elif accion == "codigo":
                    self.codigo.set(datos)
                    self.unirse.invoke()
                elif datos in self.salas:
                    self.tabla.selection_set(datos)
                    self.controles()
                    self.entrar.invoke()
                if not self.ruta_preparada:
                    self.aviso.set("Revisa la carpeta del juego en Configuración.")

        def datos(self):
            libre = not (self.activa or self.vinculando or self.entrando
                         or self.instalando_partida or self.desconectando_discord or self.cerrando)
            online = self.modo.get() == "online"
            return dict(
                online=online,
                crear=bool(libre and online and self.perfil),
                entrar=self.entrar.instate(["!disabled"]) or bool(
                    libre and online and self.perfil and not self.preparar and self.sala_seleccionada()
                    and self.sala_seleccionada()["jugadores"] < self.sala_seleccionada()["capacidad"]
                    and not any(self.sala_seleccionada().get(c) for c in ("preparando", "soy_anfitrion", "cerrada"))),
                carpeta=self.ruta.get(),
                carpeta_lista=self.ruta_preparada is not None,
                ajustes_editables=libre,
                instalando=self.instalando_partida,
                acciones_configuracion={
                    accion: boton.instate(["!disabled"])
                    for accion, boton in (
                        ("partida", self.boton_partida), ("monedas", self.boton_monedas),
                        ("restaurar", self.boton_restaurar), ("lan", self.activar_lan),
                    )
                },
                activa=self.activa, salir=self.detener.instate(["!disabled"]),
                heredada=bool(self.sala_heredada), capacidad=self.capacidad.get(),
                codigo=(PREFIJO + self.codigo_creado.get()) if self.codigo_creado.get() else "", estado=self.estado.get(),
                aviso=self.aviso.get(), detalle=self.detalle.get(),
                rutas=self.rutas_conexion.get(), ping=self.ping_jugadores.get(),
                salas_estado=self.estado_salas.get(),
                salas=[[ident, *self.tabla.item(ident, "values")]
                       for ident in self.tabla.get_children()] if online else [],
            )

    raiz = tk.Tk()
    raiz.withdraw()
    auxiliar = Auxiliar(raiz)
    auxiliar.discord.pack_forget()
    raiz.protocol("WM_DELETE_WINDOW", raiz.withdraw)
    comandos = SimpleQueue()

    def leer():
        for linea in sys.stdin.buffer:
            comandos.put(json.loads(linea))
        comandos.put(("cerrar", None))

    Thread(target=leer, daemon=True).start()
    anterior = None

    def actualizar():
        nonlocal anterior
        try:
            while not auxiliar.cerrando:
                accion, datos = comandos.get_nowait()
                auxiliar.comando(accion, datos)
                if accion == "cerrar":
                    return
        except Empty:
            pass
        estado = auxiliar.datos()
        if estado != anterior:
            print(json.dumps(estado), flush=True)
            anterior = estado
        raiz.after(100, actualizar)

    raiz.after(100, actualizar)
    raiz.mainloop()


if __name__ == "__main__":
    main()
