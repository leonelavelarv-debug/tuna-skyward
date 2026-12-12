#!/usr/bin/env python3
"""Resume las muestras de pilas de gdb (scripts/muestrear.sh): dónde pasa el
tiempo cada hilo del juego, con los nombres de Skyward Sword.

  muestras.py <carpeta de muestras> --map projects/skyward-soup01/MAP.txt -o informe.txt

Las funciones traducidas se llaman func_XXXXXXXX (la dirección del juego):
aquí se cambian por su nombre del MAP (símbolos portados a tu disco).
"""
import argparse
import collections
import glob
import os
import re

FUNC = re.compile(r'\bfunc_([0-9A-Fa-f]{8})\b')
THREAD = re.compile(r'^Thread \d+ .*\(LWP (\d+)\) "([^"]*)"')


def load_map(path):
    names = {}
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                a, _, n = line.partition(" ")
                try:
                    names[int(a, 16)] = n.strip() or a
                except ValueError:
                    pass
    return names


def parse(path):
    """-> {lwp: (nombre del hilo, [direcciones del juego, de la más interna a la externa])}"""
    out, cur = {}, None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = THREAD.match(line)
            if m:
                cur = (m.group(1), m.group(2))
                out[cur[0]] = (cur[1], [])
                continue
            if cur and line.startswith("#"):
                f = FUNC.search(line)
                if f:
                    out[cur[0]][1].append(int(f.group(1), 16))
    return {k: v for k, v in out.items() if v[1]}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("carpeta")
    ap.add_argument("--map")
    ap.add_argument("-o", "--salida", required=True)
    a = ap.parse_args()
    names = load_map(a.map)

    def nm(x):
        return "%08X %s" % (x, names.get(x, "?"))

    files = sorted(glob.glob(os.path.join(a.carpeta, "m*.txt")))
    leaf = collections.Counter()
    chains = collections.Counter()
    seen = collections.Counter()
    lines = []
    for i, f in enumerate(files):
        threads = parse(f)
        lines.append("== muestra %d: %d hilo(s) del juego" % (i + 1, len(threads)))
        for lwp, (tname, frames) in sorted(threads.items()):
            seen[lwp] += 1
            leaf[(lwp, frames[0])] += 1
            chain = tuple(frames[:12])
            chains[(lwp, chain)] += 1
            lines.append("  LWP %s %s: %s" % (lwp, tname, " <- ".join(nm(x) for x in frames[:12])))
    rep = ["# Muestras de pilas: %d" % len(files), ""]
    rep.append("## Dónde está cada hilo del juego (función más interna, veces)")
    for (lwp, x), c in leaf.most_common(40):
        rep.append("  LWP %s  %3d/%d  %s" % (lwp, c, seen[lwp], nm(x)))
    rep += ["", "## Cadenas de llamadas más repetidas"]
    for (lwp, ch), c in chains.most_common(12):
        rep.append("  LWP %s  %d veces:" % (lwp, c))
        rep += ["      " + nm(x) for x in ch]
    rep += ["", "## Todas las muestras"] + lines
    with open(a.salida, "w", encoding="utf-8") as fh:
        fh.write("\n".join(rep) + "\n")
    print("\n".join(rep[:60]))


if __name__ == "__main__":
    main()
