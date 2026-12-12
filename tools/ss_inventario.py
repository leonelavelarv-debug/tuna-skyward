#!/usr/bin/env python3
"""Inventario de Skyward Sword: qué código hace Tuna en nativo y qué se
traduce, medido con los símbolos y splits del decomp (zeldaret/ss, CC0).
Con un disco europeo, pásale la carpeta que genera ss_puerto_simbolos.py
(config/SOUP01): lo que no se confirmó al portar se traduce en vez de
sustituirse.

  ss_inventario.py <zeldaret/ss>/config/SOUE01 [--plan ss_hle_plan.json]
                   [--md docs/informes/ss_inventario.md] [--json ss_hle_SOUE01.json]
                   [--ventana 0x81800000:0x82400000]

--json escribe la tabla de sustituciones (dirección -> módulo de Tuna) que
consumirá el proyecto del traductor; se genera en tu PC, no se sube.

No lee nada de Nintendo: solo config/ del decomp.
"""
import argparse
import bisect
import collections
import json
import os
import re
import sys

def _lines(path):
    with open(path, encoding="utf-8") as fh:
        return fh.readlines()


HERE = os.path.dirname(os.path.abspath(__file__))
SYM = re.compile(r'^(\S+) = (\.\w+):0x([0-9A-Fa-f]+); // type:(\w+)(?: size:0x([0-9A-Fa-f]+))?')
SEC = re.compile(r'\s+(\.\w+)\s+start:0x([0-9A-Fa-f]+) end:0x([0-9A-Fa-f]+)')


def read_splits(path):
    """-> [(inicio, fin, ruta)] de .text/.init y {sección: fin máximo}"""
    cur, text, ends = None, [], {}
    for line in _lines(path):
        if line and not line[0].isspace() and line.rstrip().endswith(":") and not line.startswith("Sections"):
            cur = line.rstrip()[:-1]
            continue
        m = SEC.match(line)
        if m and cur:
            a, b = int(m[2], 16), int(m[3], 16)
            if m[1] in (".text", ".init"):
                text.append((a, b, cur))
            ends[m[1]] = max(ends.get(m[1], 0), b)
    return sorted(text), ends


def read_functions(path):
    out = []
    for line in _lines(path):
        m = SYM.match(line)
        if m and m[4] == "function" and m[2] in (".text", ".init"):
            # " puerto:<estado>": símbolo llevado de SOUE01 a SOUP01 sin confirmar
            out.append((int(m[3], 16), int(m[5] or "0", 16), m[1], "puerto:" not in line))
    return out


class Plan:
    def __init__(self, path):
        with open(path, encoding="utf-8") as fh:
            p = json.load(fh)
        self.rules = []
        for r in p["reglas"]:
            self.rules.append((re.compile(r["split"]) if "split" in r else None,
                               re.compile(r["simbolo"]) if "simbolo" in r else None, r))
        self.rel = p["rel"]
        self.gx = [(re.compile(c["simbolo"]), c["clase"]) for c in p["clases_gx"]]

    def classify(self, split_path, name):
        for sp, sy, r in self.rules:
            if sp and not (split_path and sp.search(split_path)):
                continue
            if sy and not sy.search(name):
                continue
            return r
        return {"destino": "traducido", "modulo": "sin clasificar", "motivo": ""}

    def gx_class(self, name):
        for rx, c in self.gx:
            if rx.search(name):
                return c
        return None


def walk(splits, funcs, classify):
    starts = [a for a, _b, _c in splits]
    for addr, size, name, safe in funcs:
        i = bisect.bisect_right(starts, addr) - 1
        path = splits[i][2] if i >= 0 and splits[i][0] <= addr < splits[i][1] else None
        yield addr, size, name, path, classify(path, name), safe


def kib(n):
    return f"{n / 1024:,.0f}".replace(",", " ")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config", help="<zeldaret/ss>/config/SOUE01")
    ap.add_argument("--plan", default=os.path.join(HERE, "ss_hle_plan.json"))
    ap.add_argument("--md")
    ap.add_argument("--json")
    ap.add_argument("--ventana", default="0x81800000:0x82400000")
    a = ap.parse_args()
    plan = Plan(a.plan)
    cfg = a.config
    if not os.path.isfile(os.path.join(cfg, "symbols.txt")):
        sys.exit(f"{cfg}: no encuentro symbols.txt (pasa config/SOUE01 del decomp)")

    by_dest = collections.Counter()
    by_dest_n = collections.Counter()
    by_mod = collections.Counter()
    by_mod_n = collections.Counter()
    gx = collections.Counter()
    gx_n = collections.Counter()
    hle = []
    dol_total = 0
    splits, _ends = read_splits(os.path.join(cfg, "splits.txt"))
    unsafe = 0
    for addr, size, name, path, r, safe in walk(splits, read_functions(os.path.join(cfg, "symbols.txt")),
                                                plan.classify):
        if r["destino"] in ("nativo", "fuera") and not safe:
            # en un disco portado (SOUP01) sin confirmar: se traduce, no se sustituye
            r = {"destino": "traducido", "modulo": "dudosa del puerto", "motivo": ""}
            unsafe += 1
        dol_total += size
        key = (r["destino"], r["modulo"])
        by_dest[r["destino"]] += size
        by_dest_n[r["destino"]] += 1
        by_mod[key] += size
        by_mod_n[key] += 1
        if r["modulo"] == "tuna_gx":
            c = plan.gx_class(name) or "otros"
            gx[c] += size
            gx_n[c] += 1
        if r["destino"] in ("nativo", "fuera"):
            hle.append({"dir": f"{addr:08X}", "nombre": name, "tam": size, "destino": r["destino"],
                        "modulo": r["modulo"]})

    # RELs: todo su código se traduce; aquí se mide la ventana fija
    rels_dir = os.path.join(cfg, "rels")
    rel_text, rel_other, rel_n, rel_fn = 0, 0, 0, 0
    biggest = []
    for rel in sorted(os.listdir(rels_dir)) if os.path.isdir(rels_dir) else []:
        sp = os.path.join(rels_dir, rel, "splits.txt")
        sy = os.path.join(rels_dir, rel, "symbols.txt")
        if not os.path.isfile(sp):
            continue
        _t, ends = read_splits(sp)
        t = (ends.get(".text", 0) + 31) & ~31
        o = sum((v + 31) & ~31 for k, v in ends.items() if k != ".text")
        rel_text += t
        rel_other += o
        rel_n += 1
        fns = read_functions(sy) if os.path.isfile(sy) else []
        rel_fn += len(fns)
        biggest.append((t, rel))
    biggest.sort(reverse=True)
    by_dest["traducido"] += rel_text
    by_dest_n["traducido"] += rel_fn
    lo, hi = (int(x, 0) for x in a.ventana.split(":"))
    window = hi - lo
    # distancia máxima de un bl (REL24): ±32 MiB desde cualquier punto de la ventana al DOL
    dol_lo = min(s[0] for s in splits)
    dol_hi = max(s[1] for s in splits)
    reach_ok = (lo + rel_text) - dol_lo < 0x2000000 and dol_hi - lo < 0x2000000

    total = dol_total + rel_text
    juego = os.path.basename(os.path.normpath(cfg))
    lines = [f"# Inventario de Skyward Sword ({juego}) para Tuna", "",
             f"Generado por `tools/ss_inventario.py` con `config/{juego}` "
             "(símbolos de zeldaret/ss, CC0) y `tools/ss_hle_plan.json`. Bytes de código (tamaño de las funciones).", "",
             "## Resumen", "",
             "| Destino | KiB | % | Funciones |", "|---|---:|---:|---:|"]
    for d in ("traducido", "nativo", "perfil", "fuera"):
        lines.append(f"| {d} | {kib(by_dest[d])} | {100 * by_dest[d] / total:.1f} | {by_dest_n[d]} |")
    lines.append(f"| **total** | {kib(total)} | 100 | {sum(by_dest_n.values())} |")
    if unsafe:
        lines += ["", f"Disco portado: {unsafe} funciones del plan nativo o fuera no se confirmaron al llevar los "
                  "símbolos y se traducen en su lugar."]
    lines += ["", f"DOL: {kib(dol_total)} KiB. RELs: {rel_n} módulos, {kib(rel_text)} KiB de `.text` "
              f"(+{kib(rel_other)} KiB de datos, rodata y bss).", "",
              "## Por módulo (DOL)", "", "| Destino | Módulo | KiB | Funciones |", "|---|---|---:|---:|"]
    for (d, m), v in sorted(by_mod.items(), key=lambda x: (x[0][0], -x[1])):
        lines.append(f"| {d} | {m} | {kib(v)} | {by_mod_n[(d, m)]} |")
    lines += ["", "## GX: por dónde entra cada función a la capa gráfica", "",
              "| Clase | Funciones | KiB |", "|---|---:|---:|"]
    for c, v in sorted(gx.items(), key=lambda x: -x[1]):
        lines.append(f"| {c} | {gx_n[c]} | {kib(v)} |")
    lines += ["", "## Ventana fija de los RELs", "",
              f"* Los {rel_n} RELs ocupan {(rel_text + rel_other) / 2**20:.2f} MiB (código "
              f"{rel_text / 2**20:.2f} + datos, rodata y bss {rel_other / 2**20:.2f}) en la ventana "
              f"`{lo:08X}`–`{hi:08X}` ({window / 2**20:.2f} MiB, justo encima de MEM1): "
              + ("**caben**" if rel_text + rel_other <= window else "**NO caben**") + ".",
              f"* El código va primero; sus saltos `bl` (REL24, ±32 MiB) hacia el DOL "
              f"(`{dol_lo:08X}`–`{dol_hi:08X}`): " + ("**alcanzan**" if reach_ok else "**NO alcanzan**") + ".",
              "* Los datos van detrás del código: se direccionan con pares `@ha`/`@l`, sin límite de distancia.",
              "* Medido con los splits del decomp; `rel_prelink.py` vuelve a comprobarlo con los RELs reales.",
              "", "Los RELs de código más grande:", ""]
    lines += [f"* `{r}`: {kib(t)} KiB" for t, r in biggest[:8]]
    md = "\n".join(lines) + "\n"
    if a.md:
        os.makedirs(os.path.dirname(os.path.abspath(a.md)), exist_ok=True)
        with open(a.md, "w", encoding="utf-8") as fh:
            fh.write(md)
    else:
        sys.stdout.write(md)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump({"juego": juego, "sustituciones": hle}, fh, indent=1, ensure_ascii=False)
        print(f"{a.json}: {len(hle)} sustituciones", file=sys.stderr)
    return 0 if rel_text + rel_other <= window and reach_ok else 2


if __name__ == "__main__":
    sys.exit(main())
