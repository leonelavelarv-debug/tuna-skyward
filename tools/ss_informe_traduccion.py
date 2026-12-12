#!/usr/bin/env python3
"""Resumen de la traducción de la fase 1 (modo sondeo).

  ss_informe_traduccion.py <generated>/functions --map <proyecto>/MAP.txt \\
      [--hle config/SOUP01/ss_hle_SOUP01.json] [--log traduccion.log] [-o informe.md]

En modo sondeo el traductor deja cada instrucción que no sabe traducir como
`UNDEFINED(0xDIR, 0xPALABRA, "mnemónico ... | motivo")` en el C++ generado.
Esto las junta por función (con el nombre del MAP) y dice si esa función ya
está en el plan nativo de Tuna (ss_hle_*.json): las que sí, no hay que
traducirlas; las que no, son trabajo nuevo.
"""
import argparse
import bisect
import collections
import json
import os
import re
import sys

UNDEF = re.compile(r'UNDEFINED\(0x([0-9A-Fa-f]{8})u?, 0x([0-9A-Fa-f]{8})u?, "([^"]*)"\)')


def load_map(path):
    addrs, names = [], {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            a, _, n = line.partition(" ")
            v = int(a, 16)
            names[v] = n.strip() or f"0x{v:08X}"
    addrs = sorted(names)
    return addrs, names


def owner(addrs, names, addr):
    i = bisect.bisect_right(addrs, addr) - 1
    return (addrs[i], names[addrs[i]]) if i >= 0 else (None, "?")


def scan(functions_dir):
    hits = {}
    for root, _dirs, files in os.walk(functions_dir):
        for fn in files:
            if not fn.endswith((".cpp", ".cc", ".h", ".inc")):
                continue
            with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as fh:
                for m in UNDEF.finditer(fh.read()):
                    hits[int(m[1], 16)] = m[3].split(" | ")[0]
    return hits


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("functions", help="carpeta functions/ que generó el traductor")
    ap.add_argument("--map", required=True)
    ap.add_argument("--hle")
    ap.add_argument("--log", help="salida del traductor (para el número de funciones)")
    ap.add_argument("-o", "--salida")
    a = ap.parse_args()
    addrs, names = load_map(a.map)
    planned = {}
    if a.hle and os.path.isfile(a.hle):
        with open(a.hle, encoding="utf-8") as fh:
            for e in json.load(fh)["sustituciones"]:
                planned[int(e["dir"], 16)] = f"{e['destino']} ({e['modulo']})"
    hits = scan(a.functions)
    by_func = collections.defaultdict(list)
    for addr, dis in sorted(hits.items()):
        start, name = owner(addrs, names, addr)
        by_func[(start, name)].append(dis.split()[0] if dis else "?")
    mnem = collections.Counter(m for v in by_func.values() for m in v)
    in_plan = {k: v for k, v in by_func.items() if k[0] in planned}
    todo = {k: v for k, v in by_func.items() if k[0] not in planned}
    translated = None
    if a.log and os.path.isfile(a.log):
        with open(a.log, encoding="utf-8", errors="replace") as fh:
            m = re.search(r"Recursively translated ([\d,.]+) functions", fh.read())
            translated = m[1] if m else None
    lines = ["# Fase 1: traducción de Skyward Sword (sondeo)", ""]
    if translated:
        lines.append(f"Funciones traducidas: **{translated}**.")
    lines += [f"Instrucciones que el traductor no sabe traducir: **{len(hits)}**, en **{len(by_func)}** funciones.",
              f"* ya en el plan nativo de Tuna (no se traducen): **{len(in_plan)}**",
              f"* fuera del plan (trabajo nuevo): **{len(todo)}**", "",
              "Por instrucción: " + ", ".join(f"`{k}` {v}" for k, v in mnem.most_common(20)), ""]
    for title, group in (("Fuera del plan nativo", todo), ("En el plan nativo", in_plan)):
        lines += [f"## {title}", "", "| Dirección | Función | Instrucciones | Plan |", "|---|---|---|---|"]
        for (start, name), ms in sorted(group.items(), key=lambda kv: kv[0][0] or 0):
            c = collections.Counter(ms)
            lines.append(f"| {start or 0:08X} | `{name}` | " + ", ".join(f"{k}×{v}" for k, v in c.items())
                         + f" | {planned.get(start, '-')} |")
        lines.append("")
    md = "\n".join(lines) + "\n"
    if a.salida:
        with open(a.salida, "w", encoding="utf-8") as fh:
            fh.write(md)
    print("\n".join(lines[:8]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
