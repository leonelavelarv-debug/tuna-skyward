#!/usr/bin/env python3
"""Comparación de ventanas ABBA en un launcher.log de KNULLI, sin dependencias."""
import re
import sys
from pathlib import Path
from statistics import median


def parse(lines, startup=None):
    windows = []
    for line in lines:
        if line.startswith("== Tuna Skyward"):
            windows.clear()  # no cruzar dos ejecuciones concatenadas
            if startup is not None:
                startup.clear()
        if startup is not None and "[ss-cs-inicio]" in line:
            startup.clear()
            startup.update(re.findall(r"\b(modo|prueba|cola)=(\d+)\b", line))
        tag = re.search(r"\[ss-(presenta|mrt|vbo|z2|cs|cola)\]", line)
        if not tag:
            continue
        name = tag.group(1)
        if name == "presenta":
            windows.append({})
        if windows:
            windows[-1][name] = {k: float(v) for k, v in
                                 re.findall(r"\b(\w+)=([0-9]+(?:\.[0-9]+)?)(?=\s|$)", line)}
    return windows


def usable(group, mode):
    for step, window in enumerate(group):
        p, c = window["presenta"], window[mode]
        if (p["negras"] or p["vsync"] != 1 or p["ruta"] != 1 or p["segundos"] <= 0 or
                not p["nuevas"] or not p["intervalos"] or not p["p95_ms"] or
                c["modo"] != 2 or c["paso"] != step or c["ruta"] != int(step in (1, 2))):
            return False
        matched = c["patron" if mode == "z2" else "aptos"]
        if c["cuadros"] <= 0 or not 0.9 * c["cuadros"] <= matched <= c["cuadros"]:
            return False
        if mode == "cs":
            q = window["cola"]
            if (q["fallos"] or q["modo"] != group[0]["cola"]["modo"] or
                    q["muestras"] != c["cuadros"] or p["nuevas"] != c["cuadros"] or
                    c["candidatas"] < matched or not c["render_ms"] or
                    not 0 <= c["envios"] <= c["salidas"] <= 4*c["envios"] or
                    c["salidas"] != c["ruta"]*c["candidatas"]):
                return False
            for name in ("cpu_ms","copias_ms"):
                if c[name] < 0: return False
            for name in ("pedido_ms","preparar_ms","solape_ms","listo_ms","valla_ms","anticipados"):
                if q[name] < 0: return False
        elif mode == "mrt":
            if c["respaldo"] or (c["ruta"] and not c["salidas"]):
                return False
        elif c["ruta"] and not (c["aciertos"] or c["grupos"]):
            return False
    for key in ("lotes", "indices"):
        values = [w["vbo" if mode == "z2" else mode][key] for w in group]
        if min(values) <= 0 or max(values) > min(values) * 1.05:
            return False
    if mode == "cs":
        density = [w["cs"]["candidatas"]/w["cs"]["cuadros"] for w in group]
        if max(density) > min(density)*1.10:
            return False
    return True


def select(windows, mode):
    groups = []
    for i in range(len(windows) - 3):
        group = windows[i:i+4]
        try:
            if usable(group, mode):
                groups.append(group)
        except KeyError:
            continue  # línea truncada o versión anterior sin datos comparables
    return groups


def compare(rows, mode):
    result = []
    for route in (0, 1):
        p = [w["presenta"] for w in rows if w[mode]["ruta"] == route]
        fps = sum(x["nuevas"] for x in p) / sum(x["segundos"] for x in p)
        result.append((fps, median(x["p95_ms"] for x in p)))
    return result


def report(lines, *, cs=False):
    startup = {}
    windows = parse(lines, startup)
    modes = [k for k in ("mrt", "z2", "cs") if any(w.get(k, {}).get("modo") == 2 for w in windows)]
    if cs and startup and (startup.get("modo") != "2" or startup.get("prueba") != "1"):
        return ("CS sin comparación. El inicio indica modo=" + startup.get("modo", "?")
                + " prueba=" + startup.get("prueba", "?")
                + ". Comprueba el perfil y el soporte del controlador. Se necesita modo=2 prueba=1.")
    if cs and "cs" not in modes:
        return ("Sin muestras de CS en la última ejecución. Comprueba [ss-cs-inicio] en launcher.log "
                "y juega al menos una ventana completa con TUNA_SS_CS=2.")
    if len(modes) != 1:
        return "Sin comparación aislada. Comprueba el modo 2 y la prueba al inicio de CS, MRT o Z2."
    mode = modes[0]
    groups = select(windows, mode)
    out = [f"{mode.upper()} · {len(groups)} ciclos válidos en {len(windows)} ventanas"]
    if mode == "mrt":
        failed = sum(w.get(mode, {}).get("respaldo", 0) for w in windows)
        out.append(f"Grupos que volvieron a la ruta original por fallo de MRT: {failed:.0f}")
    if mode == "cs":
        faults = sum(w.get("cola", {}).get("fallos", 0) for w in windows)
        out.append(f"Fallos o tiempos de espera agotados en las vallas: {faults:.0f}")
    if not groups:
        out.append("Sin conclusión. Revisa el patrón de carga, la caché, los lotes y los índices.")
        return "\n".join(out)
    rows = [w for g in groups for w in g]
    (a, pa), (b, pb) = compare(rows, mode)
    wins = 0
    for group in groups:
        (ga, _), (gb, _) = compare(group, mode)
        wins += gb > ga
    out.extend([f"FPS nuevos: {a:.2f} → {b:.2f} ({(b/a-1)*100:+.1f} %)",
                f"Mediana del p95: {pa:g} → {pb:g} ms. Mejoraron {wins}/{len(groups)} ciclos en FPS."])
    if mode == "mrt":
        draws = sum(w[mode]["pasadas"] for w in rows)
        outputs = sum(w[mode]["salidas"] for w in rows)
        out.append(f"Ruta MRT: {outputs:.0f} destinos en {draws:.0f} dibujos.")
    if mode == "cs":
        results = []
        for route in (0, 1):
            rr = [w for w in rows if w["cs"]["ruta"] == route]
            frames = sum(w["cs"]["cuadros"] for w in rr)
            def mean(tag, key):
                return sum(w[tag][key] * w["cs"]["cuadros"] for w in rr)/frames
            title = "Cómputo" if route else "Control"
            out.append(f"{title} en ms por cuadro. Render {mean('cs','render_ms'):.2f}, "
                       f"CPU del render {mean('cs','cpu_ms'):.2f}, "
                       f"copias seleccionadas {mean('cs','copias_ms'):.2f}.")
            out.append(f"  Pedido {mean('cola','pedido_ms'):.2f}, preparación {mean('cola','preparar_ms'):.2f}, "
                       f"solapada {mean('cola','solape_ms'):.2f}, listo hasta consumo {mean('cola','listo_ms'):.2f}, "
                       f"espera de valla {mean('cola','valla_ms'):.2f}.")
            results.append(mean("cs","render_ms"))
        outputs = sum(w["cs"]["salidas"] for w in rows)
        sent = sum(w["cs"]["envios"] for w in rows)
        early = sum(w["cola"]["anticipados"] for w in rows)
        out.append(f"{outputs:.0f} destinos con {sent:.0f} envíos de cómputo. "
                   f"{early:.0f} pedidos anticipados en ambas rutas.")
    if len(groups) < 3:
        out.append("Sin conclusión. Faltan ciclos válidos para llegar a tres.")
    elif mode == "cs" and (faults or results[1] > results[0]):
        out.append("Mantener el control. Revisa las vallas y el render completo.")
    elif mode == "mrt" and failed:
        out.append("Revisar el respaldo antes de fijar MRT.")
    elif b >= a*1.05 and pb <= pa and 2*wins > len(groups):
        out.append("Cumple el criterio numérico. Verifica imagen, audio y controles antes de activarlo de forma fija.")
    else:
        out.append("Mantener el control. No se alcanzó el criterio de mejora.")
    return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[2:] not in ([], ["--cs"]):
        sys.exit("Uso: python3 tools/analizar_mrt.py launcher.log [--cs]")
    with Path(sys.argv[1]).open(encoding="utf-8", errors="replace") as data:
        print(report(data, cs=len(sys.argv) == 3))
