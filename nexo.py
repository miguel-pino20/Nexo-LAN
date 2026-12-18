"""Interfaz de escritorio de Nexo Lan."""
import asyncio
from dataclasses import asdict
import os
import sys
import getpass
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog

from adaptador_lan import comando_adaptador
from aspecto import JUEGOS, RECURSOS, Portada, aplicar
from threading import Event
from discord_cliente import archivo_sesion, recuperar_sesion, guardar_sesion, vincular_discord, descargar_avatar
from perfil_discord import url_api_configurada

from encuentro import COORDINADOR, Encuentro
from conector import Buscador, Sala, conectar, nombre_valido
from puente_juego import PuenteJuego, localizar_juego, prefijo_lutris, prefijo_wine, versiones_wine
from version_juego import identificar_ejecutable


class Ventana:
    def __init__(self, raiz):
        self.raiz = raiz
        raiz.title("Nexo Lan")
        self.bucle = asyncio.new_event_loop()
        self.buscador = Buscador()
        self.sala = self.escritor = self.monitor = None
        self.encuentro = None
        self.vigilancia_blur = None
        self.puente_juego = None
        self.ocupada = False
        self.cerrando = False
        self.adaptador_listo = None
        self.comprobando_adaptador = False
        datos = json.loads(Path(__file__).with_name("juegos.json").read_text(encoding="utf-8"))
        self.catalogo = {clave: {"nombre": valor} if isinstance(valor, str) else valor
                         for clave, valor in datos.items()}
        self.preferencias = archivo_sesion().with_name("configuracion.json")
        try:
            prefs = json.loads(self.preferencias.read_text(encoding="utf8"))
        except (ValueError, OSError):
            prefs = {}
        if not isinstance(prefs, dict):
            prefs = {}
        self.carpetas = prefs.get("carpetas", {})
        if not isinstance(self.carpetas, dict):
            self.carpetas = {}
        wines = prefs.get("wines", {})
        self.wines = {k: v for k, v in wines.items() if isinstance(v, str)} if isinstance(wines, dict) else {}
        self.nat_blur = tk.BooleanVar(master=raiz, value=prefs.get("nat_blur") is True)
        self.cancelacion = Event()
        self.perfil = None
        self.token_discord = None
        self.iniciando_ssss = False
        self.modo_anterior = "lan" if prefs.get("modo") == "lan" else "online"
        modos = prefs.get("modos", {})
        self.modos = modos if isinstance(modos, dict) else {}
        self.modo = tk.StringVar(value=self.modo_anterior)
        self.nombre = tk.StringVar(value=getpass.getuser()[:40])
        self.codigo = tk.StringVar()
        self.estado = tk.StringVar(value="Sin conexión")
        self.seleccionado = prefs.get("juego") if prefs.get("juego") in self.catalogo else "prueba"
        self.ruta = tk.StringVar()
        self.capacidad = tk.StringVar()
        self.publicar = tk.BooleanVar(value=True)
        self.codigo_invitacion = tk.StringVar()
        self.mensaje_salas = tk.StringVar()
        self.publicas = {}
        self.ssss = None
        self.datos_ssss = {}
        self.actualizar_ajustes_ssss = None
        self.identidad_nexo = "Discord sin vincular"

        raiz.geometry("950x690")
        raiz.minsize(720, 660)
        aplicar(raiz)
        self.logo = tk.PhotoImage(master=raiz, file=RECURSOS / "nexo-logo.png")
        self.logo_cabecera = self.logo.subsample(16)
        raiz.iconphoto(True, self.logo_cabecera)
        cuenta = ttk.Frame(raiz, padding=(18, 9), style="Cabecera.TFrame")
        cuenta.pack(fill="x")
        ttk.Label(cuenta, text="NEXO-LAN", image=self.logo_cabecera, compound="left",
                  padding=(0, 0, 8, 0), style="Marca.TLabel").pack(side="left")
        self.discord = ttk.Button(cuenta, text="Vincular Discord", command=self.accion_discord)
        self.discord.pack(side="right")
        self.identidad = ttk.Label(cuenta, style="Cabecera.TLabel")
        self.identidad.pack(side="right", padx=(6, 12))
        self.avatar = ttk.Label(cuenta, style="Cabecera.TLabel")
        self.avatar.pack(side="right")

        barra = ttk.Frame(raiz, style="Cabecera.TFrame", padding=(9, 12))
        barra.pack(side="left", fill="y")
        self.botones_juego = {}
        self.iconos = {}
        for clave, juego in self.catalogo.items():
            sigla, acento, base = JUEGOS.get(clave, JUEGOS["prueba"])
            icono = RECURSOS / f"{clave}.png"
            if icono.is_file():
                imagen = tk.PhotoImage(master=raiz, file=icono)
                if clave == "ssss":
                    imagen = imagen.subsample(6)
            else:
                imagen = tk.PhotoImage(master=raiz, width=44, height=44)
                imagen.put(base, to=(0, 0, 44, 44))
                imagen.put(acento, to=(0, 40, 44, 44))
            self.iconos[clave] = imagen
            boton = ttk.Button(barra, image=imagen, text="" if icono.is_file() else sigla,
                               compound="center", style="Juego.TButton",
                               command=lambda c=clave: self.seleccionar(c))
            boton.pack(pady=(0, 8))
            self.botones_juego[clave] = boton
            boton.bind("<Enter>", lambda _, b=boton, n=juego["nombre"]: self.etiqueta_juego(b, n))
            boton.bind("<Leave>", self.ocultar_etiqueta)
            boton.bind("<FocusIn>", lambda _, b=boton, n=juego["nombre"]: self.etiqueta_juego(b, n))
            boton.bind("<FocusOut>", self.ocultar_etiqueta)
        self.etiqueta = ttk.Label(raiz, style="Cabecera.TLabel", padding=(10, 7))

        panel = ttk.Frame(raiz, padding=(20, 18))
        panel.pack(fill="both", expand=True)
        self.portada = Portada(panel)
        self.portada.pack(fill="x")
        acciones = ttk.Frame(panel)
        acciones.pack(fill="x", pady=(14, 12))
        self.abrir_crear = ttk.Button(acciones, text="Crear sala", style="Principal.TButton",
                                     command=self.modal_sala)
        self.abrir_crear.pack(side="left")
        self.boton_adaptador = ttk.Button(acciones, text="Preparar adaptador",
                                          command=lambda: self.ejecutar(self.instalar_adaptador))
        self.configurar = ttk.Button(acciones, text="Configuración del juego",
                                     command=self.abrir_configuracion)
        self.configurar.pack(side="right")
        self.modo_visible = ttk.Label(acciones, style="Detalle.TLabel")
        self.modo_visible.pack(side="right", padx=12)

        self.listado = ttk.Frame(panel)
        self.listado.pack(fill="both", expand=True)
        ttk.Label(self.listado, text="Salas disponibles", style="Estado.TLabel").pack(anchor="w")
        filas = ttk.Frame(self.listado)
        filas.pack(fill="both", expand=True, pady=(6, 0))
        self.tabla = ttk.Treeview(filas, columns=("host", "num", "direccion"), show="headings",
                                  height=3, selectmode="browse")
        for col, titulo, ancho in (("host", "Anfitrión", 260), ("num", "Jugadores", 100),
                                    ("direccion", "Conexión", 125)):
            self.tabla.heading(col, text=titulo)
            self.tabla.column(col, width=ancho, minwidth=72, stretch=col == "host")
        scroll = ttk.Scrollbar(filas, orient="vertical", command=self.tabla.yview)
        self.tabla.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tabla.pack(side="left", fill="both", expand=True)
        opciones = ttk.Frame(self.listado)
        opciones.pack(fill="x", pady=(5, 8))
        ttk.Label(opciones, textvariable=self.mensaje_salas, style="Detalle.TLabel",
                  wraplength=400).pack(side="left")
        self.entrar = ttk.Button(opciones, text="Entrar a la sala", command=self.entrar_seleccion)
        self.entrar.pack(side="right")
        self.tabla.bind("<<TreeviewSelect>>", self.seleccion_sala)
        self.tabla.bind("<Double-1>", lambda e: self.entrar.invoke() if self.tabla.identify_row(e.y) else None)
        self.tabla.bind("<Return>", lambda _: self.entrar.invoke())

        self.fila_codigo = ttk.Frame(panel)
        ttk.Label(self.fila_codigo, text="Código de sala").pack(side="left", padx=(0, 8))
        self.campo_codigo = ttk.Entry(self.fila_codigo, textvariable=self.codigo)
        self.campo_codigo.pack(side="left", expand=True, fill="x")
        self.unir_codigo = ttk.Button(self.fila_codigo, text="Unirse con código", command=self.entrar_codigo)
        self.unir_codigo.pack(side="right", padx=(8, 0))
        self.campo_codigo.bind("<Return>", lambda _: self.unir_codigo.invoke())

        self.invitacion = ttk.Frame(panel)
        ttk.Label(self.invitacion, text="Invitación").pack(side="left", padx=(0, 8))
        ttk.Entry(self.invitacion, textvariable=self.codigo_invitacion, state="readonly").pack(
            side="left", fill="x", expand=True)
        ttk.Button(self.invitacion, text="Copiar código", command=self.copiar).pack(side="right", padx=(8, 0))
        pie = ttk.Frame(panel)
        pie.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Label(pie, textvariable=self.estado, wraplength=450).pack(side="left")
        self.detener = ttk.Button(pie, text="Finalizar sesión", command=self.finalizar)
        self.detener.pack(side="right")

        self.cambiar(guardar=False)
        if archivo_sesion().is_file():
            self.ejecutar(self.restaurar_perfil)
        self.raiz.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.bucle.create_task(self.descubrir())
        self.bucle.create_task(self.consultar_directorio())
        self.pulso()

    def pulso(self):
        self.bucle.call_soon(self.bucle.stop)
        self.bucle.run_forever()
        self.raiz.after(25, self.pulso)

    def etiqueta_juego(self, boton, nombre):
        self.etiqueta.configure(text=nombre)
        self.etiqueta.place(x=boton.winfo_rootx() - self.raiz.winfo_rootx() + boton.winfo_width() + 12,
                            y=boton.winfo_rooty() - self.raiz.winfo_rooty() + 6)
        self.etiqueta.lift()

    def ocultar_etiqueta(self, _=None):
        self.etiqueta.place_forget()

    def seleccionar(self, clave):
        self.ocultar_etiqueta()
        if clave != self.clave() and not self.botones_juego[clave].instate(["disabled"]):
            self.seleccionado = clave
            self.codigo.set("")
            self.estado.set("Sin conexión")
            self.cambiar()

    def controles(self):
        es_ssss = self.clave() == "ssss"
        datos = self.datos_ssss
        activa = bool(self.sala or self.escritor or self.encuentro or datos.get("activa"))
        libre = not activa and not self.ocupada and not self.cerrando and not self.iniciando_ssss
        bloqueada = self.requiere_adaptador() and self.adaptador_listo is not True
        salas_disponibles = libre and not bloqueada
        seleccion = self.tabla.selection()
        entra = bool(seleccion and (seleccion[0] in self.buscador.salas or seleccion[0] in self.publicas))
        for boton, habilitado in (
            (self.abrir_crear, salas_disponibles and (self.perfil and datos.get("crear") if es_ssss else True)),
            (self.unir_codigo, salas_disponibles and (self.perfil and datos.get("crear") if es_ssss else True)),
            (self.entrar, salas_disponibles and (self.perfil and seleccion and datos.get("entrar") if es_ssss else entra)),
            (self.boton_adaptador, libre and not self.comprobando_adaptador),
            (self.detener, not self.cerrando and not self.ocupada and (datos.get("salir") if es_ssss else activa)),
            (self.discord, libre),
            (self.configurar, not self.cerrando and (self.ssss is not None if es_ssss else libre)),
        ):
            boton.state(["!disabled" if habilitado else "disabled"])
        self.campo_codigo.configure(state="normal" if salas_disponibles else "readonly")
        for clave, boton in self.botones_juego.items():
            boton.configure(style="Seleccionado.Juego.TButton" if clave == self.clave() else "Juego.TButton")
            boton.state(["!disabled" if libre or clave == self.clave() and not self.cerrando else "disabled"])
        self.identidad.configure(text=self.identidad_nexo)
        self.avatar.configure(image=getattr(self, "imagen", ""))
        self.discord.configure(text="Desconectar Discord" if self.perfil else "Vincular Discord")
        self.abrir_crear.configure(text="Reabrir sala" if es_ssss and datos.get("heredada") else "Crear sala")
        online = datos.get("online", True) if es_ssss else self.modo.get() == "online"
        modo = ("SSSS Online" if es_ssss else "Nexo-LAN Online") if online else "Red local"
        if bloqueada:
            modo = "Comprobando adaptador…" if self.comprobando_adaptador else "Adaptador requerido"
            self.boton_adaptador.pack(side="left", padx=(8, 0), after=self.abrir_crear)
        else:
            self.boton_adaptador.pack_forget()
        self.modo_visible.configure(text=modo)
        if online:
            self.fila_codigo.pack(fill="x", pady=(0, 5))
        else:
            self.fila_codigo.pack_forget()

    def requiere_adaptador(self, *, online=None):
        if online is None:
            online = self.modo.get() == "online"
        return online and self.catalogo[self.clave()].get("adaptador_online", False)

    def actualizar_adaptador(self):
        if self.requiere_adaptador() and not self.comprobando_adaptador:
            self.comprobando_adaptador = True
            self.adaptador_listo = None
            self.bucle.create_task(self.comprobar_adaptador())

    async def comprobar_adaptador(self):
        proceso = None
        try:
            proceso = await asyncio.create_subprocess_exec(
                *comando_adaptador(), stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            self.adaptador_listo = await asyncio.wait_for(proceso.wait(), 12) == 0
        except (OSError, TimeoutError, asyncio.TimeoutError):
            self.adaptador_listo = False
        finally:
            if proceso is not None and proceso.returncode is None:
                try:
                    proceso.kill()
                except ProcessLookupError:
                    pass
                await proceso.wait()
            self.comprobando_adaptador = False
            self.controles()
        return self.adaptador_listo

    async def instalar_adaptador(self):
        proceso = await asyncio.create_subprocess_exec(*comando_adaptador(instalar=True))
        await proceso.wait()
        if await self.comprobar_adaptador():
            self.estado.set("Adaptador de Nexo-LAN listo.")
        else:
            self.estado.set("Falta un adaptador operativo. Revisa el resultado de la instalación.")

    def modal(self, titulo):
        ventana = tk.Toplevel(self.raiz)
        ventana.title(titulo)
        ventana.transient(self.raiz)
        ventana.resizable(False, False)
        ventana.configure(background=self.raiz.cget("background"))
        ventana.bind("<Escape>", lambda _: ventana.destroy())
        panel = ttk.Frame(ventana, padding=20)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text=self.catalogo[self.clave()]["nombre"], style="Estado.TLabel").pack(anchor="w")
        ventana.wait_visibility()
        ventana.grab_set()
        ventana.focus_set()
        return ventana, panel

    def modal_sala(self):
        es_ssss = self.clave() == "ssss"
        datos = self.datos_ssss
        online = es_ssss or self.modo.get() == "online"
        heredada = es_ssss and datos.get("heredada")
        maximo = self.catalogo[self.clave()].get("max_jugadores", 16)
        ventana, panel = self.modal("Reabrir sala" if heredada else "Crear sala")
        capacidad = tk.StringVar(master=ventana, value=datos.get("capacidad", "4") if heredada else self.capacidad.get())
        publicar = tk.BooleanVar(master=ventana, value=True if heredada else self.publicar.get())
        fila = ttk.Frame(panel)
        fila.pack(fill="x", pady=(14, 8))
        ttk.Label(fila, text="Jugadores (incluido el anfitrión)").pack(side="left", padx=(0, 10))
        ttk.Combobox(fila, textvariable=capacidad, values=list(range(min(2, maximo), maximo + 1)),
                     width=4, state="disabled" if heredada else "readonly").pack(side="right")
        if online:
            casilla = ttk.Checkbutton(panel, text="Mostrar mi sala en el listado público", variable=publicar)
            casilla.pack(anchor="w", pady=(0, 8))
            if heredada:
                casilla.state(["disabled"])

        def confirmar():
            if self.abrir_crear.instate(["disabled"]):
                ventana.destroy()
                return
            self.capacidad.set(capacidad.get())
            self.publicar.set(publicar.get())
            ventana.destroy()
            if es_ssss:
                self.enviar_ssss("crear", [int(self.capacidad.get()), self.publicar.get()])
            else:
                self.ejecutar(self.crear_codigo if online else self.crear)

        ttk.Button(panel, text="Reabrir sala" if heredada else "Crear sala", style="Principal.TButton",
                   command=confirmar).pack(side="right", pady=(10, 0))
        ttk.Button(panel, text="Cancelar", command=ventana.destroy).pack(side="right", padx=8, pady=(10, 0))

    def copiar(self):
        self.raiz.clipboard_clear()
        self.raiz.clipboard_append(self.codigo_invitacion.get())

    def mostrar_invitacion(self, codigo):
        if codigo:
            self.codigo_invitacion.set(codigo)
            self.invitacion.pack(fill="x", pady=(3, 0))
        else:
            self.codigo_invitacion.set("")
            self.invitacion.pack_forget()

    def elegir_carpeta(self, padre):
        ruta = filedialog.askdirectory(parent=padre, initialdir=self.ruta.get() or None)
        if ruta:
            juego = self.clave()
            clave_carpeta = self.catalogo[juego].get("carpeta_compartida", juego)
            self.carpetas[clave_carpeta] = ruta
            self.ruta.set(ruta)
            self.guardar()

    def abrir_configuracion(self):
        if self.clave() == "ssss":
            self.abrir_configuracion_ssss()
            return
        ventana, panel = self.modal("Configuración del juego")
        ttk.Label(panel, text="Carpeta del juego").pack(anchor="w", pady=(12, 4))
        fila = ttk.Frame(panel)
        fila.pack(fill="x")
        ttk.Entry(fila, textvariable=self.ruta, state="readonly", width=42).pack(side="left", fill="x", expand=True)
        ttk.Button(fila, text="Examinar…", command=lambda: self.elegir_carpeta(ventana)).pack(side="right", padx=(8, 0))
        if self.catalogo[self.clave()].get("ejecutables"):
            self.mostrar_version_juego(ventana, panel, self.ruta)
        clave = self.clave()
        juego = self.catalogo[clave]
        if juego.get("trafico_lan") and sys.platform == "win32":
            ttk.Label(panel, text="Nexo-LAN abrirá el juego de Windows al crear o unirte a una sala Online.",
                      wraplength=460, style="Detalle.TLabel").pack(anchor="w", pady=(6, 0))
        if juego.get("trafico_lan") and sys.platform.startswith("linux"):
            opciones = {"Lutris (inicio manual)": "", **versiones_wine()}
            guardado = self.wines.get(clave, "")
            if guardado not in opciones.values():
                opciones["Wine guardado (no disponible)"] = guardado
            elegido = next(nombre for nombre, ruta in opciones.items() if ruta == guardado)
            ttk.Label(panel, text="Versión de Wine o Proton para el modo Online").pack(anchor="w", pady=(8, 4))
            selector = ttk.Combobox(panel, values=list(opciones), state="readonly")
            selector.set(elegido)
            selector.pack(fill="x")
            estado_puente = tk.StringVar(master=ventana)
            comando_lutris = tk.StringVar(master=ventana)

            def comprobar_carpeta_online():
                comando_lutris.set("")
                boton_lutris.pack_forget()
                wine = self.wines.get(clave, "")
                try:
                    ejecutable = localizar_juego(self.ruta.get(), juego["ejecutables"])
                    if wine:
                        prefijo_wine(ejecutable, wine)
                except (OSError, ValueError) as error:
                    estado_puente.set(str(error))
                else:
                    if wine:
                        estado_puente.set("Al entrar a una sala Online, el juego se abrirá con la versión seleccionada.")
                    else:
                        comando_lutris.set(prefijo_lutris(ejecutable))
                        estado_puente.set("Pega el prefijo en Opciones del sistema de Lutris y abre el juego allí.")
                        boton_lutris.pack(anchor="w", pady=(4, 0))

            def cambiar_wine(_):
                self.wines[clave] = opciones[selector.get()]
                self.guardar()
                comprobar_carpeta_online()

            selector.bind("<<ComboboxSelected>>", cambiar_wine)

            def copiar_prefijo():
                self.raiz.clipboard_clear()
                self.raiz.clipboard_append(comando_lutris.get())
                estado_puente.set("Prefijo copiado. Pégalo en Prefijo del comando de Lutris.")

            ttk.Label(panel, textvariable=estado_puente, wraplength=460, style="Detalle.TLabel").pack(
                anchor="w", pady=(6, 0))
            boton_lutris = ttk.Button(panel, text="Copiar prefijo de Lutris", command=copiar_prefijo)
            self.observar_carpeta(ventana, self.ruta, comprobar_carpeta_online)
        ttk.Label(panel, text="Modo de juego").pack(anchor="w", pady=(12, 4))
        modos = ttk.Frame(panel)
        modos.pack(fill="x")
        opciones_modo = (("online", "Nexo-LAN Online"),)
        if not juego.get("solo_online"):
            opciones_modo += (("lan", "Red local"),)
        for valor, titulo in opciones_modo:
            ttk.Radiobutton(modos, text=titulo, value=valor, variable=self.modo,
                            command=self.cambiar_modo).pack(side="left", padx=(0, 12))
        if clave == "blur":
            ttk.Checkbutton(panel, text="Reservar UDP por NAT-PMP al crear o entrar en salas online de Blur",
                            variable=self.nat_blur, command=self.guardar).pack(anchor="w", pady=(10, 0))
            ttk.Label(panel, text="Se recuerda entre sesiones. La reserva se libera al salir.",
                      style="Detalle.TLabel").pack(anchor="w")
        ttk.Label(panel, text="Nombre del jugador").pack(anchor="w", pady=(12, 4))
        ttk.Entry(panel, textvariable=self.nombre, state="readonly" if self.perfil else "normal").pack(fill="x")
        ttk.Button(panel, text="Cerrar", command=ventana.destroy).pack(anchor="e", pady=(12, 0))

    def mostrar_version_juego(self, ventana, panel, carpeta):
        detectada = tk.StringVar(master=ventana)
        huella = tk.StringVar(master=ventana)
        referencia = tk.StringVar(master=ventana)
        resultado = tk.StringVar(master=ventana)
        juego = self.catalogo[self.clave()]
        rutas = juego["ejecutables"]
        nombre = Path(rutas[0]).name
        versiones = juego.get("versiones_sha256", {})

        def validar():
            huella.set("")
            detectada.set(f"Pendiente de leer {nombre}")
            ruta = carpeta.get()
            if not ruta:
                resultado.set(f"Selecciona la carpeta del juego para leer {nombre}.")
                return
            try:
                version, calculada = identificar_ejecutable(ruta, rutas, versiones)
            except OSError:
                resultado.set(f"No se pudo leer {nombre} en la carpeta seleccionada.")
                return
            huella.set(calculada)
            reconocida = versiones.get(calculada)
            detectada.set(version)
            esperada = referencia.get().strip().lower()
            if not esperada and reconocida:
                resultado.set(f"{nombre} coincide con la referencia registrada de la versión {reconocida}.")
            elif not esperada:
                resultado.set("Comparte la huella o pega la de una copia de referencia.")
            elif len(esperada) != 64 or any(c not in "0123456789abcdef" for c in esperada):
                resultado.set("La huella de referencia debe tener 64 caracteres hexadecimales.")
            elif calculada == esperada:
                resultado.set(f"Los archivos {nombre} son idénticos.")
            else:
                resultado.set(f"Los archivos {nombre} son diferentes.")

        ttk.Label(panel, text="Versión detectada").pack(anchor="w", pady=(12, 4))
        ttk.Label(panel, textvariable=detectada).pack(anchor="w")
        ttk.Label(panel, text=f"SHA-256 de {nombre}").pack(anchor="w", pady=(8, 4))
        ttk.Entry(panel, textvariable=huella, state="readonly", width=66).pack(fill="x")
        ttk.Label(panel, text="SHA-256 de otro jugador (opcional)").pack(anchor="w", pady=(8, 4))
        ttk.Entry(panel, textvariable=referencia).pack(fill="x")
        ttk.Button(panel, text="Validar ejecutable", command=validar).pack(anchor="w", pady=(6, 0))
        ttk.Label(panel, textvariable=resultado, wraplength=460).pack(anchor="w", pady=(4, 0))

        def limpiar_resultado(*_):
            resultado.set("Pulsa Validar ejecutable para comparar las huellas.")

        referencia.trace_add("write", limpiar_resultado)
        self.observar_carpeta(ventana, carpeta, validar)

    @staticmethod
    def observar_carpeta(ventana, carpeta, actualizar):
        def limpiar_observador(evento):
            if evento.widget == ventana:
                carpeta.trace_remove("write", observador)

        observador = carpeta.trace_add("write", lambda *_: actualizar())
        ventana.bind("<Destroy>", limpiar_observador, add="+")
        actualizar()

    def abrir_configuracion_ssss(self):
        ventana, panel = self.modal("Configuración del juego")
        carpeta = tk.StringVar(master=ventana)
        modo = tk.StringVar(master=ventana)
        estado = tk.StringVar(master=ventana)

        def examinar():
            inicial = Path(carpeta.get()).expanduser()
            ruta = filedialog.askdirectory(parent=ventana, title="Carpeta que contiene SSSS.exe",
                                           initialdir=inicial if inicial.is_dir() and carpeta.get() else Path.home())
            if ruta:
                self.enviar_ssss("carpeta", ruta)

        ttk.Label(panel, text="Carpeta que contiene SSSS.exe").pack(anchor="w", pady=(14, 4))
        fila = ttk.Frame(panel)
        fila.pack(fill="x")
        campo = ttk.Entry(fila, textvariable=carpeta, state="readonly", width=52)
        campo.pack(side="left", fill="x", expand=True)
        selector = ttk.Button(fila, text="Examinar…", command=examinar)
        selector.pack(side="right", padx=(8, 0))
        self.mostrar_version_juego(ventana, panel, carpeta)

        ttk.Label(panel, text="Modo de juego").pack(anchor="w", pady=(14, 4))
        modos = ttk.Frame(panel)
        modos.pack(fill="x")
        radios = []
        for valor, titulo in (("online", "SSSS Online"), ("lan", "Red local")):
            radio = ttk.Radiobutton(modos, text=titulo, value=valor, variable=modo,
                                    command=lambda v=valor: self.enviar_ssss("modo", v))
            radio.pack(side="left", padx=(0, 12))
            radios.append(radio)

        ttk.Separator(panel).pack(fill="x", pady=12)
        botones = {}
        for accion, titulo in (
            ("partida", "Descargar e instalar partida base"),
            ("monedas", "Aplicar 99.999.999 monedas"),
            ("restaurar", "Restaurar configuración de sala"),
            ("lan", "Preparar red local"),
        ):
            boton = ttk.Button(panel, text=titulo, command=lambda a=accion: self.enviar_ssss(a))
            boton.pack(anchor="w", pady=(0, 6))
            botones[accion] = boton
        ttk.Label(panel, textvariable=estado, style="Detalle.TLabel", wraplength=450).pack(
            fill="x", pady=(6, 0))
        ttk.Button(panel, text="Cerrar", command=ventana.destroy).pack(anchor="e", pady=(12, 0))

        def actualizar():
            datos = self.datos_ssss
            ruta = datos.get("carpeta", "")
            if carpeta.get() != ruta:
                carpeta.set(ruta)
                campo.xview_moveto(1)
            online = datos.get("online", True)
            modo.set("online" if online else "lan")
            editable = datos.get("ajustes_editables")
            for control in (selector, *radios):
                control.state(["!disabled" if editable else "disabled"])
            acciones = datos.get("acciones_configuracion", {})
            for accion, boton in botones.items():
                boton.state(["!disabled" if acciones.get(accion) else "disabled"])
            if online:
                botones["lan"].pack_forget()
            elif not botones["lan"].winfo_manager():
                botones["lan"].pack(anchor="w", pady=(0, 6), after=botones["restaurar"])
            if not self.ssss:
                mensaje = datos.get("salas_estado", "SSSS Online no está disponible.")
            elif datos.get("instalando"):
                mensaje = datos.get("estado", "")
            elif datos.get("estado") in ("Partida base", "Error al instalar la partida"):
                mensaje = datos.get("aviso", "")
            elif not ruta:
                mensaje = "Selecciona la carpeta donde está SSSS.exe."
            else:
                mensaje = datos.get("detalle") or "Verificando la carpeta del juego…"
            estado.set(mensaje)

        def limpiar(evento):
            if evento.widget == ventana:
                self.actualizar_ajustes_ssss = None

        ventana.bind("<Destroy>", limpiar)
        self.actualizar_ajustes_ssss = actualizar
        actualizar()
        self.enviar_ssss("configurar")

    def cambiar_modo(self):
        self.modos[self.clave()] = self.modo.get()
        self.publicas.clear()
        self.guardar()
        self.actualizar_adaptador()
        self.refrescar()
        self.controles()

    def guardar(self):
        try:
            self.preferencias.parent.mkdir(parents=True, exist_ok=True)
            self.preferencias.write_text(json.dumps(dict(juego=self.clave(), modo=self.modo_anterior,
                                                         modos=self.modos, carpetas=self.carpetas,
                                                         wines=self.wines, nat_blur=self.nat_blur.get())), encoding="utf8")
        except OSError as error:
            self.estado.set(str(error))

    def cambiar(self, guardar=True):
        clave = self.clave()
        juego = self.catalogo[clave]
        modo = self.modos.get(clave, self.modo_anterior)
        self.modo.set("lan" if modo == "lan" and not juego.get("solo_online") else "online")
        self.portada.seleccionar(clave, juego["nombre"])
        clave_carpeta = juego.get("carpeta_compartida", clave)
        self.ruta.set(self.carpetas.get(clave_carpeta, ""))
        self.capacidad.set(str(juego.get("max_jugadores", 16)))
        self.publicar.set(True)
        self.publicas.clear()
        self.actualizar_adaptador()
        if guardar:
            self.guardar()
        if clave == "ssss":
            if self.ssss is None:
                self.iniciando_ssss = True
                self.bucle.create_task(self.conectar_ssss())
            else:
                self.actualizar_ssss()
        self.refrescar()
        self.controles()

    def accion_discord(self):
        self.ejecutar(self.desvincular if self.perfil else self.vincular)

    async def desvincular(self):
        archivo_sesion().unlink(missing_ok=True)
        self.perfil = None
        self.token_discord = None
        self.identidad_nexo = "Discord sin vincular"
        self.imagen = ""
        self.nombre.set(getpass.getuser()[:40])
        self.sincronizar_discord()
        self.estado.set("Discord desconectado")

    def sincronizar_discord(self):
        self.enviar_ssss("sesion", {"perfil": asdict(self.perfil), "token": self.token_discord}
                         if self.perfil else None)

    def seleccion_sala(self, _=None):
        if self.clave() == "ssss":
            seleccion = self.tabla.selection()
            self.enviar_ssss("seleccionar", seleccion[0] if seleccion else "")
        self.controles()

    def entrar_seleccion(self):
        if self.clave() == "ssss":
            seleccion = self.tabla.selection()
            if seleccion:
                self.enviar_ssss("entrar", seleccion[0])
        else:
            self.ejecutar(self.unirse)

    def entrar_codigo(self):
        if self.clave() == "ssss":
            self.enviar_ssss("codigo", self.codigo.get())
        else:
            self.ejecutar(self.usar_codigo)

    def finalizar(self):
        if self.clave() == "ssss":
            self.enviar_ssss("salir")
        else:
            self.ejecutar(self.salir)

    async def conectar_ssss(self):
        try:
            await self.abrir_auxiliar_ssss()
        except (OSError, ValueError) as error:
            self.datos_ssss = {"salas_estado": f"No se pudo abrir SSSS. {error}"}
            self.refrescar()
        finally:
            self.iniciando_ssss = False
            self.controles()

    async def abrir_auxiliar_ssss(self):
        carpeta = Path(__file__).resolve().with_name("ssss_integrado")
        puente = Path(__file__).resolve().with_name("puente_ssss.py")
        python_local = carpeta / ".venv-descubrir" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        interprete = str(python_local) if python_local.is_file() else sys.executable
        self.ssss = await asyncio.create_subprocess_exec(
            interprete, "-B", "-u", str(puente), cwd=carpeta,
            env={**os.environ, "SSSS_API_URL": url_api_configurada()},
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, limit=524288)
        self.bucle.create_task(self.leer_ssss(self.ssss))
        if self.cerrando:
            self.cerrar_ssss()
        else:
            self.sincronizar_discord()

    def enviar_ssss(self, accion, datos=None):
        if self.ssss and not self.ssss.stdin.is_closing():
            self.ssss.stdin.write(json.dumps([accion, datos]).encode() + b"\n")

    async def leer_ssss(self, proceso):
        while linea := await proceso.stdout.readline():
            try:
                datos = json.loads(linea)
            except ValueError:
                continue
            if not isinstance(datos, dict) or "salas" not in datos:
                continue
            self.datos_ssss = datos
            if self.clave() == "ssss" and not self.cerrando:
                self.actualizar_ssss()
        await proceso.wait()
        self.ssss = None
        self.datos_ssss = {"salas_estado": "SSSS Online se cerró. Cambia de juego y vuelve para abrirlo."}
        if self.clave() == "ssss" and not self.cerrando:
            self.actualizar_ssss()

    def actualizar_ssss(self):
        datos = self.datos_ssss
        self.estado.set(" · ".join(datos[c] for c in ("estado", "detalle", "aviso", "rutas", "ping") if datos.get(c)))
        self.mostrar_invitacion(datos.get("codigo"))
        self.refrescar()
        self.controles()
        if self.actualizar_ajustes_ssss:
            self.actualizar_ajustes_ssss()

    async def restaurar_perfil(self):
        resultado = await asyncio.to_thread(recuperar_sesion, url_api_configurada())
        if resultado:
            await self.mostrar_perfil(*resultado)

    async def vincular(self):
        api = url_api_configurada()
        if not api:
            raise ValueError("Configura la URL HTTPS de Discord de Nexo-LAN.")
        self.cancelacion.clear()
        self.estado.set("Autoriza el acceso en Discord y vuelve a esta ventana.")
        resultado = await asyncio.to_thread(vincular_discord, api, self.cancelacion, lambda _: None)
        if resultado:
            perfil, token = resultado
            await asyncio.to_thread(guardar_sesion, api, token)
            await self.mostrar_perfil(perfil, token)

    async def mostrar_perfil(self, perfil, token):
        self.perfil = perfil
        self.token_discord = token
        self.sincronizar_discord()
        self.nombre.set(perfil.nombre[:40])
        self.identidad_nexo = f"{perfil.nombre} · ID {perfil.steam_id}"
        avatar = await asyncio.to_thread(descargar_avatar, perfil)
        if avatar:
            try:
                self.imagen = tk.PhotoImage(data=avatar)
            except tk.TclError:
                self.imagen = ""
        self.estado.set("Discord vinculado")

    def clave(self):
        return self.seleccionado

    def refrescar(self):
        if self.clave() == "ssss":
            filas = self.datos_ssss.get("salas", [])
            visibles = {ident for ident, *_ in filas}
            for identificador in self.tabla.get_children():
                if identificador not in visibles:
                    self.tabla.delete(identificador)
            for ident, nombre, cantidad in filas:
                valores = (nombre, cantidad, "SSSS Online")
                if self.tabla.exists(ident):
                    self.tabla.item(ident, values=valores)
                else:
                    self.tabla.insert("", "end", iid=ident, values=valores)
            self.mensaje_salas.set(self.datos_ssss.get("salas_estado", "Abriendo SSSS Online…"))
            return
        visibles = set()
        encuentro = self.encuentro
        if encuentro and not encuentro.llena and (encuentro.anfitrion or encuentro.participantes):
            ident = "online/" + encuentro.codigo
            visibles.add(ident)
            nombre = self.nombre.get() if encuentro.anfitrion else "Anfitrión remoto"
            ocupacion = f"{encuentro.participantes}/{encuentro.cupo}" if encuentro.participantes else "Conectando…"
            valores = (nombre, ocupacion, "Jellymangel")
            if self.tabla.exists(ident):
                self.tabla.item(ident, values=valores)
            else:
                self.tabla.insert("", 0, iid=ident, values=valores)
                self.tabla.see(ident)
        if self.modo.get() == "online":
            for codigo, (nombre, cantidad, capacidad) in self.publicas.items():
                if encuentro and codigo == encuentro.invitacion:
                    continue
                visibles.add(codigo)
                valores = (nombre, f"{cantidad}/{capacidad}", "Jellymangel")
                if self.tabla.exists(codigo):
                    self.tabla.item(codigo, values=valores)
                else:
                    self.tabla.insert("", "end", iid=codigo, values=valores)
        for ident, (juego, nombre, cuantos, ip, _, puerto_juego, cupo, _) in self.buscador.salas.items():
            if juego != self.clave() or self.modo.get() != "lan":
                continue
            visibles.add(ident)
            valores = (nombre, f"{cuantos}/{cupo}", f"{ip}:{puerto_juego}" if puerto_juego else "—")
            if self.tabla.exists(ident):
                self.tabla.item(ident, values=valores)
            else:
                self.tabla.insert("", "end", iid=ident, values=valores)
        for ident in self.tabla.get_children():
            if ident not in visibles:
                self.tabla.delete(ident)
        self.mensaje_salas.set("" if visibles else "No hay salas disponibles.")
        if self.sala:
            self.mostrar(self.sala.jugadores())

    async def consultar_directorio(self):
        while True:
            clave = self.clave()
            if clave != "ssss" and self.modo.get() == "online":
                try:
                    filas = await asyncio.wait_for(self.leer_directorio(clave), 5)
                except (ValueError, OSError, TimeoutError, asyncio.TimeoutError):
                    filas = []
                if self.clave() == clave and self.modo.get() == "online":
                    self.publicas = {codigo: (nombre, cantidad, capacidad)
                                     for codigo, nombre, cantidad, capacidad in filas}
                    self.refrescar()
                    self.controles()
            await asyncio.sleep(4)

    async def leer_directorio(self, clave):
        lector, escritor = await asyncio.open_connection(COORDINADOR[0], 47603, limit=131072)
        try:
            escritor.write(clave.encode() + b"\n")
            return json.loads(await lector.readline())
        finally:
            escritor.close()

    async def descubrir(self):
        try:
            await self.buscador.abrir()
            while True:
                self.buscador.buscar()
                self.refrescar()
                await asyncio.sleep(1)
        except OSError as error:
            self.estado.set(str(error))

    def mostrar(self, jugadores):
        self.estado.set("En la sala · " + ", ".join(jugadores))

    def ejecutar(self, accion):
        if self.ocupada:
            return
        self.ocupada = True
        self.controles()
        async def operar():
            try:
                await accion()
            except (OSError, ValueError, KeyError, TimeoutError, asyncio.TimeoutError) as error:
                self.estado.set(str(error) or "La sala dejó de responder.")
            finally:
                self.ocupada = False
                self.controles()
        self.bucle.create_task(operar())

    def jugador(self):
        nombre = self.nombre.get().strip()
        if not nombre_valido(nombre):
            raise ValueError("Introduce un nombre de entre 1 y 40 caracteres.")
        return nombre

    async def crear_codigo(self):
        await self.abrir_encuentro(True)

    async def usar_codigo(self):
        await self.abrir_encuentro(False)

    async def abrir_encuentro(self, anfitrion):
        clave = self.clave()
        juego = self.catalogo[clave]
        perfil = juego.get("trafico_lan")
        ejecutable = localizar_juego(self.ruta.get(), juego["ejecutables"]) if perfil else None
        if self.requiere_adaptador(online=True) and not await self.comprobar_adaptador():
            raise ValueError("Prepara el adaptador de Nexo-LAN antes de crear o unirte a una sala online.")
        abriendo_juego = False
        ultimo_estado = ""
        ventana_sin_confirmar = False

        def estado_encuentro(mensaje):
            nonlocal ultimo_estado
            ultimo_estado = mensaje
            if not abriendo_juego:
                aviso = "Ventana del juego sin confirmar · " if ventana_sin_confirmar else ""
                self.estado.set(aviso + mensaje)
            self.refrescar()

        encuentro = Encuentro(clave, anfitrion, self.codigo.get(),
                              int(self.capacidad.get()) if anfitrion else juego.get("max_jugadores", 16),
                              estado_encuentro)
        if anfitrion and self.publicar.get():
            encuentro.nombre_publico = self.jugador()
        await encuentro.abrir(reservar_udp=self.nat_blur.get())
        if ejecutable:
            puente = None
            try:
                await asyncio.wait_for(encuentro.asignado.wait(), 12)
                if encuentro.llena:
                    raise ValueError("La sala está llena.")
                puente = PuenteJuego(encuentro, perfil, self.juego_cerrado)
                wine = self.wines.get(clave, "")
                abriendo_juego = True
                auto = sys.platform == "win32" or bool(wine)
                self.estado.set("Abriendo juego…" if auto else "Preparando la red del juego…")
                try:
                    nombre_blur = self.perfil.nombre if clave == "blur" and self.perfil else ""
                    if encuentro.finalizada.is_set():
                        raise ValueError("El anfitrión cerró la sala.")
                    await puente.abrir(ejecutable, wine, nombre_blur)
                    if auto:
                        ventana_sin_confirmar = not await puente.esperar_ventana(ejecutable)
                finally:
                    abriendo_juego = False
                estado_encuentro(ultimo_estado)
            except BaseException:
                try:
                    if puente:
                        await puente.cerrar()
                finally:
                    await encuentro.cerrar_sala()
                raise
            self.puente_juego = puente
        self.encuentro = encuentro
        if clave == "blur" and not anfitrion:
            self.vigilancia_blur = self.bucle.create_task(self.vigilar_blur(encuentro))
        self.codigo.set(encuentro.invitacion)
        if anfitrion:
            self.mostrar_invitacion(encuentro.invitacion)
        self.refrescar()

    def juego_cerrado(self):
        puente = self.puente_juego
        if self.cerrando or puente is None:
            return

        async def finalizar():
            await self.salir()
            if puente.detalle_cierre:
                self.estado.set(puente.detalle_cierre.splitlines()[0])
            elif puente.proceso and puente.proceso.returncode:
                codigo = puente.proceso.returncode
                registro = f" Revisa {puente.ruta_registro.name}." if puente.ruta_registro else ""
                self.estado.set(f"El juego o el adaptador terminó con código {codigo}.{registro}")

        self.ejecutar(finalizar)

    async def crear(self):
        juego = self.catalogo[self.clave()]
        sala = Sala(self.clave(), self.jugador(), juego.get("puerto"), int(self.capacidad.get()))
        await sala.abrir()
        self.sala = sala
        self.mostrar(sala.jugadores())

    async def unirse(self):
        seleccion = self.tabla.selection()
        if not seleccion:
            raise ValueError("Selecciona una sala disponible.")
        ident = seleccion[0]
        if ident in self.publicas:
            self.codigo.set(ident)
            await self.usar_codigo()
            return
        sala = self.buscador.salas.get(ident)
        if sala is None:
            raise ValueError("La sala dejó de estar disponible.")
        _, _, _, ip, puerto, *_ = sala
        lector, self.escritor, jugadores = await conectar(ip, puerto, ident, self.jugador())
        self.mostrar(jugadores)
        self.monitor = self.bucle.create_task(self.escuchar(lector))

    async def escuchar(self, lector):
        try:
            while datos := await lector.readline():
                jugadores = json.loads(datos)
                if not isinstance(jugadores, list) or not all(map(nombre_valido, jugadores)):
                    break
                self.mostrar(jugadores)
        except (OSError, ValueError):
            pass
        self.escritor.close()
        self.escritor = None
        self.estado.set("Se cerró la conexión con la sala.")
        self.controles()

    async def vigilar_blur(self, encuentro):
        await encuentro.finalizada.wait()
        while self.ocupada:
            await asyncio.sleep(0.1)
        if self.encuentro is encuentro and not self.cerrando:
            async def finalizar():
                await self.salir()
                self.estado.set("El anfitrión cerró la sala de Blur.")
            self.ejecutar(finalizar)

    async def salir(self):
        if self.vigilancia_blur:
            self.vigilancia_blur.cancel()
            self.vigilancia_blur = None
        if self.encuentro:
            await self.encuentro.avisar_cierre()
        error_puente = None
        if self.puente_juego:
            try:
                await self.puente_juego.cerrar()
            except OSError as error:
                error_puente = str(error)
            finally:
                self.puente_juego = None
        if self.encuentro:
            await self.encuentro.cerrar_sala()
            self.encuentro = None
            self.refrescar()
        if self.monitor:
            self.monitor.cancel()
            self.monitor = None
        if self.escritor:
            self.escritor.close()
            self.escritor = None
        if self.sala:
            await self.sala.cerrar()
            self.sala = None
        self.mostrar_invitacion("")
        self.estado.set(error_puente or "Saliste de la sala.")

    def cerrar(self):
        if self.cerrando:
            return
        self.cerrando = True
        self.cancelacion.set()
        self.cerrar_ssss()
        if self.ssss:
            self.estado.set("Finalizando SSSS Online…")
        self.controles()
        self.esperar_cierre()

    def cerrar_ssss(self):
        if self.ssss:
            self.enviar_ssss("cerrar")
            self.ssss.stdin.close()

    def esperar_cierre(self):
        if self.ssss or self.ocupada or self.iniciando_ssss:
            self.raiz.after(100, self.esperar_cierre)
            return
        for tarea in asyncio.all_tasks(self.bucle):
            tarea.cancel()
        pendientes = asyncio.all_tasks(self.bucle)
        self.bucle.run_until_complete(asyncio.gather(*pendientes, return_exceptions=True))
        self.bucle.run_until_complete(self.salir())
        if hasattr(self.buscador, "udp"):
            self.buscador.udp.close()
        self.bucle.run_until_complete(asyncio.sleep(0))
        self.bucle.close()
        self.raiz.destroy()


if __name__ == "__main__":
    raiz = tk.Tk()
    Ventana(raiz)
    raiz.mainloop()
