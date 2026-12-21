#!/usr/bin/env python3
"""Resume y compara el rendimiento de uno o varios launcher.log de la RG35XX H.

    python3 tools/rendimiento.py res100.log res75.log res50.log
    python3 tools/rendimiento.py launcher.log --saltar 6

Cada archivo es un arranque. Se usan las ventanas de 10 s del host (pantalla,
renderizados, hilo principal, juego) y, si están, los bloques [ss-efb],
[ss-render] y [ss-presenta]. Se descartan las primeras ventanas (compilación de
shaders y carga) y las que tienen menos de 1 cuadro renderizado por segundo
(pantallas de carga o negro). Todas las cifras son medianas por ventana.

El primer archivo es la referencia. Si los arranques usan distinto TUNA_SS_RES
(línea [ss-res-inicio]), se estima qué parte del tiempo de render depende del
número de píxeles del EFB: si casi todo, el límite es la GPU y la memoria; si
casi nada, la CPU (lotes, estado y controlador) o el propio juego.
"""
import argparse
import re
import statistics
import sys

NUM = r"([-+]?\d+(?:[.,]\d+)?)"

PANTALLA = re.compile(r"pantalla " + NUM + r" fps, cuadros del juego grabados " + NUM +
                      r"/s, renderizados " + NUM + r"/s, esperas al renderer " + NUM + r"/s")
HILO = re.compile(r"hilo principal por vuelta: update " + NUM + r", render " + NUM +
                  r" por cuadro nuevo \(máx " + NUM + r"\), presentar " + NUM + r", swap " + NUM)
JUEGO = re.compile(r"juego por cuadro: GX \(intérprete \+ grabación\) " + NUM +
                   r" ms; preparación del renderer " + NUM + r" ms")
RES = re.compile(r"\[ss-res-inicio\] efb=(\d+)x(\d+) octavos=(\d+)")
HOST_EFB = re.compile(r"host: pantalla \d+x\d+.*?, EFB (\d+)x(\d+)")
EFB = re.compile(r"\[ss-efb\] .*?render_ms p50=" + NUM + r" p95=" + NUM)
RENDER = re.compile(r"\[ss-render\] modo=\d+ n=(\d+) ms_cuadro color=" + NUM + r" z=" + NUM +
                    r" xfb=" + NUM + r" formato=" + NUM + r" or=" + NUM + r" resto=" + NUM +
                    r".*? lotes=(\d+)")
GXHILO = re.compile(r"\[ss-gxhilo\] cuadros=(\d+) paquetes=\d+ espera_juego_ms=" + NUM)
GXHILO_MOTIVO = re.compile(r"espera_token_ms=" + NUM + r" sync_drawdone=\d+ espera_drawdone_ms=" + NUM)
GPUTIEMPO = re.compile(r"\[ss-gputiempo\] n=\d+ ms_gpu_cuadro total=" + NUM + r" dibujos=" + NUM + r" color=" + NUM +
                       r" z=" + NUM + r" xfb=" + NUM + r" formato=" + NUM)
PERFIL = re.compile(r'perfil "([^"]+)": \d+ muestras \(' + NUM + r" ms de CPU\)")
PERFIL_SEG = 20.0   # port_tuna_prof_report(20.0) en host.cpp
FUNCION = re.compile(r"^\[tuna-gx\]\s+(propio|incl\.)\s+" + NUM + r"%\s+(.+?)\s*$")
# SIGPROF con reloj de CPU por hilo solo dispara en cada tic del núcleo: con
# HZ=100 (KNULLI en la H700) son 100 muestras/s como máximo aunque se pidan
# 500. Un hilo al 100 % da ~100 muestras/s, no 500.
TICS = (100, 250, 300, 1000)
PRESENTA = re.compile(r"\[ss-presenta\] .*? fps=" + NUM + r" .*?intervalos=(\d+) p95_ms=(\d+)")

CAMPOS = (
    ("pantalla", "pantalla (fps)"),
    ("renderizados", "cuadros renderizados/s"),
    ("grabados", "cuadros del juego/s"),
    ("esperas", "esperas al renderer/s"),
    ("render_ms", "render por cuadro (ms)"),
    ("update_ms", "update (ms)"),
    ("swap_ms", "swap (ms)"),
    ("gx_ms", "juego: GX (ms)"),
    ("prep_ms", "preparación (ms)"),
    ("efb_p50", "[ss-efb] p50 (ms)"),
    ("efb_p95", "[ss-efb] p95 (ms)"),
    ("color", "[ss-render] copias color (ms)"),
    ("z", "[ss-render] copias Z (ms)"),
    ("xfb", "[ss-render] XFB (ms)"),
    ("formato", "[ss-render] cambios de formato (ms)"),
    ("or", "[ss-render] OR (ms)"),
    ("resto", "[ss-render] dibujos y resto (ms)"),
    ("lotes", "[ss-render] lotes por cuadro"),
    ("cpu_juego", "CPU hilo del juego (%)"),
    ("cpu_principal", "CPU hilo principal/render (%)"),
    ("cpu_preparación", "CPU hilo de preparación (%)"),
    ("cpu_gx", "CPU hilo GX (%)"),
    ("gxhilo_espera", "[ss-gxhilo] espera del juego por cuadro (ms)"),
    ("gxhilo_token", "[ss-gxhilo] espera en token del PE (ms/cuadro)"),
    ("gxhilo_drawdone", "[ss-gxhilo] espera en draw done (ms/cuadro)"),
    ("gpu_total", "[ss-gputiempo] GPU por cuadro (ms)"),
    ("gpu_dibujos", "[ss-gputiempo] GPU dibujos (ms)"),
    ("gpu_color", "[ss-gputiempo] GPU copias color (ms)"),
    ("gpu_z", "[ss-gputiempo] GPU copias Z (ms)"),
    ("gpu_xfb", "[ss-gputiempo] GPU XFB (ms)"),
    ("gpu_formato", "[ss-gputiempo] GPU cambios de formato (ms)"),
    ("presenta_fps", "[ss-presenta] imágenes nuevas/s"),
    ("presenta_p95", "[ss-presenta] p95 intervalo (ms)"),
)


def _f(text):
    return float(text.replace(",", "."))


class Arranque:
    def __init__(self, nombre):
        self.nombre = nombre
        self.efb = (640, 528)
        self.octavos = 8
        self.ventanas = []      # pantalla + hilo + juego
        self.bloques = {}       # campo -> lista de valores de [ss-*]
        self.saltar_perfil = 1  # el primer informe incluye arranque y shaders
        self._perfil = {}       # hilo -> [muestras, {propio}, {inclusivo}]
        self._perfil_reportes = {}
        self._perfil_hilo = None
        self._perfil_n = None
        self._perfil_muestras = 0.0
        self._primera_funcion = True

    def _anadir(self, campo, valor):
        self.bloques.setdefault(campo, []).append(valor)

    def leer(self, lineas):
        actual = None
        for linea in lineas:
            m = PANTALLA.search(linea)
            if m:
                actual = dict(zip(("pantalla", "grabados", "renderizados", "esperas"), map(_f, m.groups())))
                self.ventanas.append(actual)
                continue
            m = HILO.search(linea)
            if m and actual is not None:
                upd, ren, _, _, swap = map(_f, m.groups())
                actual.update(update_ms=upd, render_ms=ren, swap_ms=swap)
                continue
            m = JUEGO.search(linea)
            if m and actual is not None:
                actual.update(gx_ms=_f(m.group(1)), prep_ms=_f(m.group(2)))
                continue
            m = RES.search(linea)
            if m:
                self.efb = (int(m.group(1)), int(m.group(2)))
                self.octavos = int(m.group(3))
                continue
            m = HOST_EFB.search(linea)
            if m and not RES.search(linea):
                self.efb = (int(m.group(1)), int(m.group(2)))
                if self.efb[0] < 640:
                    self.octavos = max(1, round(self.efb[0] * 8 / 640))
                continue
            m = EFB.search(linea)
            if m:
                self._anadir("efb_p50", _f(m.group(1)))
                self._anadir("efb_p95", _f(m.group(2)))
                continue
            m = RENDER.search(linea)
            if m:
                n = max(1, int(m.group(1)))
                for campo, valor in zip(("color", "z", "xfb", "formato", "or", "resto"), m.groups()[1:7]):
                    self._anadir(campo, _f(valor))
                self._anadir("lotes", int(m.group(8)) / n)
                continue
            m = GPUTIEMPO.search(linea)
            if m:
                for campo, valor in zip(("gpu_total", "gpu_dibujos", "gpu_color", "gpu_z", "gpu_xfb", "gpu_formato"),
                                        m.groups()):
                    self._anadir(campo, _f(valor))
                continue
            m = GXHILO.search(linea)
            if m:
                cuadros = max(1, int(m.group(1)))
                self._anadir("gxhilo_espera", _f(m.group(2)) / cuadros)
                mm = GXHILO_MOTIVO.search(linea)
                if mm:
                    self._anadir("gxhilo_token", _f(mm.group(1)) / cuadros)
                    self._anadir("gxhilo_drawdone", _f(mm.group(2)) / cuadros)
                continue
            m = PERFIL.search(linea)
            if m:
                hilo = m.group(1)
                self._anadir("mps_" + hilo, _f(m.group(2)) / 2.0 / PERFIL_SEG)  # muestras por segundo
                self._perfil_n = self._perfil.setdefault(hilo, [0, {}, {}])
                self._perfil_hilo = hilo
                self._perfil_muestras = _f(m.group(2)) / 2.0
                self._perfil_reportes[hilo] = self._perfil_reportes.get(hilo, 0) + 1
                self._primera_funcion = True
                continue
            m = FUNCION.search(linea)
            if m and self._perfil_hilo:
                if self._perfil_reportes[self._perfil_hilo] > self.saltar_perfil:
                    tabla = self._perfil_n[1] if m.group(1) == "propio" else self._perfil_n[2]
                    tabla[m.group(3)] = tabla.get(m.group(3), 0.0) + _f(m.group(2)) * self._perfil_muestras / 100.0
                    if m.group(1) == "propio" and tabla is self._perfil_n[1] and self._primera_funcion:
                        self._perfil_n[0] += self._perfil_muestras
                    self._primera_funcion = False
                continue
            self._perfil_hilo = None
            self._primera_funcion = True
            m = PRESENTA.search(linea)
            if m and int(m.group(2)) > 0:
                self._anadir("presenta_fps", _f(m.group(1)))
                self._anadir("presenta_p95", float(m.group(3)))

    def validas(self, saltar):
        return [v for v in self.ventanas[saltar:] if v.get("renderizados", 0) >= 1.0 and "render_ms" in v]

    def resumen(self, saltar, saltar_bloques):
        vs = self.validas(saltar)
        out = {"ventanas": len(vs)}
        for campo in ("pantalla", "renderizados", "grabados", "esperas", "render_ms", "update_ms", "swap_ms",
                      "gx_ms", "prep_ms"):
            valores = [v[campo] for v in vs if campo in v]
            if valores:
                out[campo] = statistics.median(valores)
        for campo, valores in self.bloques.items():
            valores = valores[saltar_bloques:]
            if valores and not campo.startswith("mps_"):
                out[campo] = statistics.median(valores)
        tasas = [v for c, vals in self.bloques.items() if c.startswith("mps_") for v in vals]
        if tasas:
            hz = next((t for t in TICS if max(tasas) <= t * 1.02), TICS[-1])
            out["tic_hz"] = hz
            for c, vals in self.bloques.items():
                if c.startswith("mps_") and vals[saltar_bloques:]:
                    out["cpu_" + c[4:]] = min(100.0, 100.0 * statistics.median(vals[saltar_bloques:]) / hz)
        # Techo del juego: en el cuarto de ventanas con el render más rápido,
        # ¿entrega el juego más cuadros? Si no, el hilo del juego también limita.
        rapidas = sorted(vs, key=lambda v: v["render_ms"])[:max(1, len(vs) // 4)]
        if len(vs) >= 8:
            out["rapidas_render_ms"] = statistics.median(v["render_ms"] for v in rapidas)
            out["rapidas_juego"] = statistics.median(v["grabados"] for v in rapidas)
        return out


def diagnostico(r):
    """Qué limita los cuadros en un arranque, en una o dos frases."""
    if not r.get("ventanas"):
        return "sin ventanas válidas: juega más de un minuto fuera de las pantallas de carga"
    fps = r.get("renderizados", 0)
    render = r.get("render_ms", 0)
    ocupado = fps * render / 1000.0
    partes = ["el hilo de render pasa el %.0f %% del tiempo dibujando" % (100 * ocupado)]
    if ocupado >= 0.8:
        partes.append("es el límite: el juego espera al render" if r.get("esperas", 0) > 0 else "es el límite")
    elif r.get("grabados", 0) <= fps * 1.05:
        partes.append("el juego no entrega más cuadros: el límite está en el hilo del juego")
    else:
        partes.append("hay margen: revisa swap y presentación")
    rr, rj = r.get("rapidas_render_ms"), r.get("rapidas_juego")
    if rr and rj and r.get("esperas", 0) < 0.5 and 1000.0 / rr > 1.2 * rj and rj <= 1.1 * r.get("grabados", rj):
        partes.append("aun con el render más rápido (%.0f ms, daría %.1f/s) el juego entrega %.1f cuadros/s: "
                      "el hilo del juego también es un techo" % (rr, 1000.0 / rr, rj))
    cj = r.get("cpu_juego")
    if cj is not None:
        partes.append("el hilo del juego usa el %.0f %% de un núcleo" % cj)
        if cj >= 90 and r.get("esperas", 0) < 0.5:
            partes.append("está saturado: cada ms que se le quite al juego son cuadros")
    return "; ".join(partes)


def fraccion_pixeles(ref, otro, q_ref, q_otro):
    """Parte del render que escala con los píxeles: r = (1 - f) + f * q."""
    if not ref.get("render_ms") or not otro.get("render_ms") or q_ref == q_otro:
        return None
    q = q_otro / q_ref
    r = otro["render_ms"] / ref["render_ms"]
    return (1.0 - r) / (1.0 - q)


def funciones(arranque, n, salida):
    """Funciones más caras de cada hilo, sumadas de todos los informes de 20 s.

    Cada informe lista solo las 15 primeras: las cifras son un mínimo y el
    resto del tiempo se reparte entre muchas funciones pequeñas."""
    for hilo, (total, propio, incl) in arranque._perfil.items():
        if not total:
            continue
        print("  hilo \"%s\" (%d muestras)" % (hilo, total), file=salida)
        filas_p = sorted(propio.items(), key=lambda kv: -kv[1])[:n]
        filas_i = sorted(incl.items(), key=lambda kv: -kv[1])[:n]
        for i in range(max(len(filas_p), len(filas_i))):
            izq = "%5.1f%%  %-52s" % (100 * filas_p[i][1] / total, filas_p[i][0][:52]) if i < len(filas_p) else " " * 60
            der = "%5.1f%%  %s" % (100 * filas_i[i][1] / total, filas_i[i][0][:52]) if i < len(filas_i) else ""
            print("    " + izq + "  " + der, file=salida)


def _fmt(v):
    return "-" if v is None else ("%.2f" % v if abs(v) < 100 else "%.1f" % v)


def informe(arranques, saltar, saltar_bloques, salida=sys.stdout):
    res = [a.resumen(saltar, saltar_bloques) for a in arranques]
    ancho = max(34, *(len(a.nombre) + 2 for a in arranques))
    col = max(14, *(len(a.nombre) + 2 for a in arranques))
    p = lambda s="": print(s, file=salida)
    p("%-*s" % (ancho, "") + "".join("%*s" % (col, a.nombre[-col + 1:]) for a in arranques))
    p("%-*s" % (ancho, "EFB") + "".join("%*s" % (col, "%dx%d" % a.efb) for a in arranques))
    p("%-*s" % (ancho, "ventanas de 10 s válidas") + "".join("%*d" % (col, r["ventanas"]) for r in res))
    for campo, titulo in CAMPOS:
        if not any(campo in r for r in res):
            continue
        fila = "%-*s" % (ancho, titulo)
        for i, r in enumerate(res):
            v = r.get(campo)
            texto = _fmt(v)
            if i and v is not None and res[0].get(campo):
                texto += " (%+.0f%%)" % (100.0 * (v / res[0][campo] - 1))
            fila += "%*s" % (col, texto)
        p(fila)
    if any("tic_hz" in r for r in res):
        p("(CPU por hilo: muestras/s del perfil entre %d, el tic del núcleo)" % max(r.get("tic_hz", 0) for r in res))
    p()
    for a, r in zip(arranques, res):
        p("%s: %s" % (a.nombre, diagnostico(r)))
    q = [(a.efb[0] * a.efb[1]) for a in arranques]
    for i in range(1, len(arranques)):
        f = fraccion_pixeles(res[0], res[i], q[0], q[i])
        if f is None:
            continue
        p()
        p("%s frente a %s: el EFB tiene el %.0f %% de los píxeles y el render tarda el %.0f %%." % (
            arranques[i].nombre, arranques[0].nombre, 100.0 * q[i] / q[0],
            100.0 * res[i]["render_ms"] / res[0]["render_ms"]))
        f = max(0.0, min(1.0, f))
        p("  ≈ %.0f %% del render depende de los píxeles (GPU y memoria) y %.0f %% no (CPU, lotes, controlador)." % (
            100 * f, 100 * (1 - f)))
        if f >= 0.6:
            p("  Siguiente paso: menos pasadas y menos tráfico por píxel (copias del EFB, cambios de formato, Z).")
        elif f <= 0.3:
            p("  Siguiente paso: menos lotes y cambios de estado por cuadro; la resolución apenas ayuda.")
        else:
            p("  Límite mixto: conviene atacar a la vez las pasadas del EFB y el número de lotes.")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("logs", nargs="+", help="launcher.log de cada arranque (el primero es la referencia)")
    ap.add_argument("--saltar", type=int, default=3,
                    help="ventanas de 10 s iniciales que se descartan (por defecto 3)")
    ap.add_argument("--perfil", type=int, default=10,
                    help="funciones por hilo del perfil (TUNA_PROFILE=1) que se muestran; 0 = ninguna")
    ap.add_argument("--saltar-bloques", type=int, default=2,
                    help="bloques [ss-*] iniciales que se descartan (por defecto 2)")
    a = ap.parse_args(argv)
    rutas = [r.replace("\\", "/") for r in a.logs]
    cortos = [r.rsplit("/", 1)[-1] for r in rutas]
    if len(set(cortos)) < len(cortos):      # varios launcher.log: usar la carpeta
        cortos = ["/".join(r.rsplit("/", 2)[-2:]) for r in rutas]
    arranques = []
    for ruta, corto in zip(a.logs, cortos):
        arr = Arranque(corto)
        with open(ruta, encoding="utf-8", errors="replace") as fh:
            arr.leer(fh)
        arranques.append(arr)
    informe(arranques, a.saltar, a.saltar_bloques)
    if a.perfil > 0 and any(arr._perfil for arr in arranques):
        print()
        print("Perfil por hilo (propio | inclusivo, % de las muestras del hilo):")
        for arr in arranques:
            if arr._perfil:
                print(arr.nombre)
                funciones(arr, a.perfil, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
