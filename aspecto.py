"""Estilos y catálogo visual del launcher."""
from pathlib import Path
import tkinter as tk
from tkinter import ttk

FONDO = "#101722"
PANEL = "#182332"
BORDE = "#304158"
TEXTO = "#edf3ff"
SUAVE = "#a6b6cc"
ACENTO = "#7ce2d0"
RECURSOS = Path(__file__).with_name("recursos")
JUEGOS = {
    "prueba": ("LAN", "#7ce2d0", "#183c42"),
    "swat4_competitivo": ("S4", "#98b8f0", "#253959"),
    "nfsmw2005": ("MW", "#f2a866", "#523325"),
    "ssss": ("SS", "#f1ce7f", "#503a45"),
    "ssss_tap": ("TAP", "#f1ce7f", "#503a45"),
    "warcraft3": ("WC3", "#e8bb75", "#473626"),
    "warcraft3_tft": ("TFT", "#9dd9ee", "#263f55"),
}


def aplicar(raiz):
    raiz.configure(background=FONDO)
    raiz.option_add("*TCombobox*Listbox.background", PANEL)
    raiz.option_add("*TCombobox*Listbox.foreground", TEXTO)
    estilo = ttk.Style(raiz)
    estilo.theme_use("clam")
    estilo.configure(".", background=FONDO, foreground=TEXTO, bordercolor=BORDE,
                     lightcolor=BORDE, darkcolor=BORDE, troughcolor=FONDO,
                     font=("TkDefaultFont", 10))
    estilo.configure("Cabecera.TFrame", background=PANEL)
    estilo.configure("Cabecera.TLabel", background=PANEL)
    estilo.configure("Marca.TLabel", background=PANEL, foreground=ACENTO,
                     font=("TkDefaultFont", 15, "bold"))
    estilo.configure("Estado.TLabel", font=("TkDefaultFont", 12, "bold"))
    estilo.configure("Detalle.TLabel", foreground=SUAVE)
    estilo.configure("TButton", background=PANEL, padding=(12, 7))
    estilo.map("TButton", background=[("active", BORDE)],
               foreground=[("disabled", "#8392a8")])
    estilo.configure("Principal.TButton", background=ACENTO, foreground=FONDO)
    estilo.map("Principal.TButton", background=[("disabled", PANEL), ("active", "#a4faeb")],
               foreground=[("disabled", "#8392a8")])
    estilo.configure("Juego.TButton", padding=5, anchor="center", width=4)
    estilo.configure("Seleccionado.Juego.TButton", background=BORDE, bordercolor=ACENTO)
    for control in ("TEntry", "TCombobox"):
        estilo.configure(control, fieldbackground=PANEL, background=PANEL, insertcolor=TEXTO,
                         arrowcolor=TEXTO, selectbackground=BORDE, selectforeground=TEXTO)
        estilo.map(control, fieldbackground=[("readonly", PANEL), ("disabled", FONDO)],
                   foreground=[("disabled", SUAVE)])
    for control in ("TCheckbutton", "TRadiobutton"):
        estilo.configure(control, indicatorbackground=PANEL)
        estilo.map(control, indicatorbackground=[("selected", ACENTO)], background=[("active", PANEL)])
    estilo.configure("Treeview", background=PANEL, fieldbackground=PANEL, rowheight=31)
    estilo.configure("Treeview.Heading", background=BORDE)
    estilo.map("Treeview", background=[("selected", "#305964")])
    estilo.map("Treeview.Heading", background=[("active", BORDE)])


class Portada(tk.Canvas):
    def __init__(self, padre):
        super().__init__(padre, height=208, background=FONDO, highlightthickness=0)
        self.clave = self.nombre = ""
        self.ilustraciones = {}
        for clave in JUEGOS:
            archivo = RECURSOS / f"{clave}.png"
            if clave == "prueba" or not archivo.is_file():
                continue
            imagen = tk.PhotoImage(master=self, file=archivo)
            self.ilustraciones[clave] = imagen if clave == "ssss" else imagen.zoom(2)
        self.bind("<Configure>", self.dibujar)

    def seleccionar(self, clave, nombre):
        self.clave, self.nombre = clave, nombre
        self.dibujar()

    def dibujar(self, _=None):
        ancho, alto = self.winfo_width(), self.winfo_height()
        if not self.clave or ancho < 2:
            return
        self.delete("all")
        _, acento, base = JUEGOS.get(self.clave, JUEGOS["prueba"])
        self.create_rectangle(0, 0, ancho, alto, fill=base, outline="")
        for x in range(ancho // 2, ancho + alto, 37):
            self.create_line(x, 0, x - alto, alto, fill=BORDE)
        corte = int(ancho * .66)
        self.create_polygon(0, 0, corte + 100, 0, corte, alto, 0, alto,
                            fill="#141e2c", outline="")
        if self.clave == "ssss":
            self.create_image(ancho - 116, alto // 2, image=self.ilustraciones[self.clave])
        else:
            self.create_polygon(ancho - 101, 24, ancho - 27, 99, ancho - 129, alto - 20,
                                ancho - 203, 110, outline=acento, fill=base, width=2)
            imagen = self.ilustraciones.get(self.clave)
            if imagen is not None:
                self.create_image(ancho - 115, alto // 2, image=imagen)
            else:
                self.create_text(ancho - 115, alto // 2, text=JUEGOS.get(self.clave, JUEGOS["prueba"])[0],
                                 fill=acento, font=("TkDefaultFont", 26, "bold"))
        self.create_line(26, 54, 66, 54, fill=acento, width=3)
        self.create_text(26, 67, text=self.nombre, anchor="nw", fill=TEXTO,
                         width=max(260, ancho - 265),
                         font=("TkDefaultFont", 25 if ancho < 710 else 30, "bold"))
