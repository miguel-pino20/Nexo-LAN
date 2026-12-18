"""Registro de metadatos de Blur. No guarda direcciones ni contenido."""
from collections import Counter, deque
from datetime import datetime, timezone
import struct


class RegistroBlur:
    def __init__(self, ruta, bucle):
        self.bucle = bucle
        self.lineas = deque(maxlen=5000)
        self.cuentas = Counter()
        if ruta.is_file():
            ruta.replace(ruta.with_suffix(".anterior.log"))
        self.archivo = ruta.open("x", encoding="utf8")
        self.archivo.write("UTC evento rival ruta secuencia protocolo puertos bytes\n")
        self.temporizador = bucle.call_later(1, self.volcar)

    def anotar(self, evento, trama=b"", rival="-", ruta="-", secuencia=0):
        if self.archivo.closed:
            return
        tipo = puertos = "-"
        if len(trama) >= 34 and trama[12:14] == b"\x08\x00":
            tipo = {6: "TCP", 17: "UDP"}.get(trama[23], str(trama[23]))
            inicio = 14 + (trama[14] & 15) * 4
            frag = int.from_bytes(trama[20:22], "big")
            if frag & 0x3fff:
                tipo += "-fragmento"
            if not frag & 0x1fff and tipo.startswith(("TCP", "UDP")) and 34 <= inicio <= len(trama)-4:
                a, b = struct.unpack_from("!HH", trama, inicio)
                puertos = f"{a}>{b}"
        ahora = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        self.lineas.append(f"{ahora} {evento} {rival} {ruta} {secuencia} {tipo} {puertos} {len(trama)}\n")
        self.cuentas[evento] += 1

    def volcar(self, fin=False):
        if self.archivo.closed:
            return
        try:
            if self.archivo.tell() >= 32 * 1024 * 1024:
                self.archivo.seek(0)
                self.archivo.truncate()
            self.archivo.writelines(self.lineas)
            self.lineas.clear()
            if fin:
                self.archivo.write(f"Totales {dict(self.cuentas)}\n")
            self.archivo.flush()
        except OSError:
            fin = True
        if fin:
            self.archivo.close()
        else:
            self.temporizador = self.bucle.call_later(1, self.volcar)

    def cerrar(self):
        self.temporizador.cancel()
        self.volcar(fin=True)


def comparar(emisor, receptor, rival, origen):
    """Compara únicamente secuencias enviadas al otro puesto."""
    entradas = {}
    for linea in receptor:
        campos = linea.split()
        if len(campos) == 8 and campos[1:3] == ["entrada", origen]:
            entradas[campos[4]] = datetime.fromisoformat(campos[0])
    segundos = {}
    for linea in emisor:
        campos = linea.split()
        if len(campos) != 8 or campos[1:3] != ["envio", rival]:
            continue
        instante = datetime.fromisoformat(campos[0])
        cuenta, demoras = segundos.setdefault((campos[0][:19], campos[3]), [Counter(), []])
        cuenta["envios"] += 1
        if campos[4] in entradas:
            demoras.append((entradas[campos[4]] - instante).total_seconds() * 1000)
    return segundos


if __name__ == "__main__":
    import sys
    from pathlib import Path
    from statistics import median

    a, b = [Path(ruta).read_text(encoding="utf8").splitlines() for ruta in sys.argv[1:]]
    print("UTC sentido ruta enviados sin_entrada diferencia_mediana_ms (incluye desfase de relojes)")
    muestras = {}
    for origen, rival, envio, entrada in (("A", "B", a, b), ("B", "A", b, a)):
        for (hora, ruta), (cuenta, demoras) in comparar(envio, entrada, rival, origen).items():
            muestras.setdefault(ruta, {}).setdefault(origen, []).extend(demoras)
            n = cuenta["envios"]
            print(hora, origen + ">" + rival, ruta, n, n-len(demoras),
                  round(median(demoras)) if demoras else "-")

    # El desfase constante entre relojes se cancela al sumar ambos sentidos.
    for ruta, sentidos in muestras.items():
        if sentidos.get("A") and sentidos.get("B"):
            ida, vuelta = (median(sentidos[p]) for p in "AB")
            print(f"{ruta} · ida y vuelta estimada {ida + vuelta:.0f} ms "
                  f"· desfase aproximado del reloj B respecto a A {(ida - vuelta)/2000:+.2f} s")
