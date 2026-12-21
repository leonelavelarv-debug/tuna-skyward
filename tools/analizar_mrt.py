#!/usr/bin/env python3
"""Comparación de ventanas ABBA en un launcher.log de KNULLI, sin dependencias."""
import re
import sys
from pathlib import Path
from statistics import median


def parse(lines):
    windows = []
    for line in lines:
        if line.startswith("== Tuna Skyward"):
            windows.clear()  # no cruzar dos ejecuciones concatenadas
        tag = re.search(r"\[ss-(presenta|mrt|vbo|z2)\]", line)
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
        matched = c["aptos" if mode == "mrt" else "patron"]
        if c["cuadros"] <= 0 or not 0.9 * c["cuadros"] <= matched <= c["cuadros"]:
            return False
        if mode == "mrt":
            if c["respaldo"] or (c["ruta"] and not c["salidas"]):
                return False
        elif c["ruta"] and not (c["aciertos"] or c["grupos"]):
            return False
    for key in ("lotes", "indices"):
        values = [w[mode if mode == "mrt" else "vbo"][key] for w in group]
        if min(values) <= 0 or max(values) > min(values) * 1.05:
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


def report(lines):
    windows = parse(lines)
    modes = [k for k in ("mrt", "z2") if any(w.get(k, {}).get("modo") == 2 for w in windows)]
    if len(modes) != 1:
        return "Sin comparación aislada. Comprueba [ss-mrt-inicio] o [ss-z2-inicio] con modo=2."
    mode = modes[0]
    groups = select(windows, mode)
    out = [f"{mode.upper()} · {len(groups)} ciclos válidos en {len(windows)} ventanas"]
    if mode == "mrt":
        failed = sum(w.get(mode, {}).get("respaldo", 0) for w in windows)
        out.append(f"Grupos que volvieron a la ruta original por fallo de MRT: {failed:.0f}")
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
    if len(groups) < 3:
        out.append("Sin conclusión. Faltan ciclos válidos para llegar a tres.")
    elif mode == "mrt" and failed:
        out.append("Revisar el respaldo antes de fijar MRT.")
    elif b >= a*1.05 and pb <= pa and 2*wins > len(groups):
        out.append("Cumple el criterio numérico. Verifica imagen, audio y controles antes de activarlo de forma fija.")
    else:
        out.append("Mantener el control. No se alcanzó el criterio de mejora.")
    return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Uso: python3 tools/analizar_mrt.py launcher.log")
    with Path(sys.argv[1]).open(encoding="utf-8", errors="replace") as data:
        print(report(data))
