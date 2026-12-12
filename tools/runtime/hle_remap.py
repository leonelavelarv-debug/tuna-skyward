#!/usr/bin/env python3
"""Inventario de las sustituciones nativas (HLE) del runtime de WiiCompiled
y su equivalente en Zelda Skyward Sword.

  hle_remap.py <runtime de WiiCompiled-tuna> <config/SOUP01/symbols.txt> \
               [--mkw-symbols third_party/mkw/config/RMCP01/symbols.txt] [--juego SOUP01]
               [--md x.md] [--json x.json]

Copiado del port de Super Mario Galaxy 2 de Tuna (tools/galaxy2/hle_remap.py)
y generalizado. Los símbolos portados a SOUP01 que no se confirmaron
(" puerto:<estado>") no se usan: mover una sustitución a una dirección
dudosa rompería el juego.

El runtime de WiiCompiled sustituye funciones del juego por código nativo
fijándolas por DIRECCIÓN de Mario Kart Wii PAL (PPC_NATIVE_OVERRIDE(801A7EE4,
OSLockMutex_HLE_801a7ee4, ...)). Con otro juego esas direcciones caen en
funciones cualquiera, así que cada una hay que llevarla a su dirección en
el juego. Aquí se intenta por el NOMBRE que el runtime da a la función (que casi
siempre es el del SDK) contra los símbolos del decomp.

Clases:
  único        un símbolo del juego con ese nombre: candidato directo
  varios       más de un símbolo posible: elegir a mano
  sin nombre   no hay símbolo del juego con ese nombre (o el juego no tiene la función)
  MKW          archivo exclusivo de Mario Kart Wii (no se porta)
Además lista los MKW_GADDR(...) (direcciones de datos o funciones fijas
del juego), que siempre requieren revisión manual.

Con --mkw-symbols (decomp de Mario Kart Wii, doldecomp/mkw, CC0) se usa el
nombre REAL de la función o variable de MKW en esa dirección PAL, que es
más fiable que el nombre que le puso el runtime, y además se intenta
llevar cada MKW_GADDR(...) al juego (función o variable con el mismo nombre).

Un nombre igual no demuestra que la función haga lo mismo: comprobarlo con
los bytes antes de usar la sustitución en el juego.
"""
import argparse
import bisect
import collections
import json
import os
import re
import sys

MKW_ONLY = re.compile(r'(^|/)(vr/|product/|boot_race\.cpp|strap_scene\.cpp|egg_decomp\.cpp|task_thread\.cpp|'
                      r'recomp_mod_loader\.cpp|music_attenuation\.cpp)')
PATTERNS = [
    re.compile(r'PPC_NATIVE_OVERRIDE(?:_VOID)?\(\s*([0-9A-Fa-f]{8})\s*,\s*(\w+)'),
    re.compile(r'REGISTER_NATIVE_(?:FUNCTION(?:_AS)?|WRAPPER_AS|REPLACEMENT_AS)\(\s*0x([0-9A-Fa-f]{8})\s*,\s*(\w+)'),
    re.compile(r'REGISTER_TRANSLATED_FUNCTION\(\s*0x([0-9A-Fa-f]{8})\s*,\s*(\w+)'),
]
NAMED_ADDR = [  # el nombre lleva la dirección al final
    re.compile(r'EXI_CHANNEL_STUB\(\s*(\w+?)_([0-9A-Fa-f]{8})\b'),
    re.compile(r'PPC_SPR_STUB_BODY\(\s*(\w+?)_([0-9A-Fa-f]{8})\b'),
]
GADDR = re.compile(r'(\w+)?[^\n]{0,40}?MKW_GADDR(?:_CT)?\(\s*([0-9A-Fa-f]{8})\s*\)')
SUFFIX = re.compile(r'(_(HLE|hle|stub|Stub|native|Native|impl|Impl|wrapper))+$|_[0-9A-Fa-f]{6,8}$')


def scan_runtime(root, include_public=False):
    regs, gaddrs = [], []
    for dp, _, fns in os.walk(root):
        for fn in sorted(fns):
            if not fn.endswith((".cpp", ".cc", ".h", ".inc")):
                continue
            path = os.path.join(dp, fn)
            rel = os.path.relpath(path, root).replace("\\", "/")
            with open(path, encoding="utf-8", errors="replace") as source:
                text = source.read()
            if "#define PPC_NATIVE_OVERRIDE" in text or "#define MKW_GADDR" in text:
                continue  # definición de las macros, no un uso
            for rx in PATTERNS:
                for m in rx.finditer(text):
                    regs.append({"file": rel, "pal": int(m.group(1), 16), "name": m.group(2)})
            for rx in NAMED_ADDR:
                for m in rx.finditer(text):
                    if m.group(0).startswith("#define"):
                        continue
                    regs.append({"file": rel, "pal": int(m.group(2), 16), "name": m.group(1)})
            for m in GADDR.finditer(text):
                gaddrs.append({"file": rel, "pal": int(m.group(2), 16), "context": m.group(1) or ""})
    if include_public:
        public = os.path.join(os.path.dirname(root), "include")
        extra_regs, extra_gaddrs = scan_runtime(public)
        for item in extra_regs + extra_gaddrs:
            item["file"] = "../include/" + item["file"]
        regs.extend(extra_regs)
        gaddrs.extend(extra_gaddrs)
    # una misma dirección puede registrarse por dos macros (p. ej. _AS + firma)
    seen, uniq = set(), []
    for r in regs:
        k = (r["file"], r["pal"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    return uniq, gaddrs


# ---------------------------------------------- símbolos del juego --------
def cw_qualifiers(s):
    """Lista de nombres de clase de un sufijo CodeWarrior (Q23EGG6Thread o 6Thread)."""
    out = []
    if s.startswith("Q") and len(s) > 1 and s[1].isdigit():
        n, i = int(s[1]), 2
        for _ in range(n):
            j = i
            while j < len(s) and s[j].isdigit():
                j += 1
            if j == i:
                break
            ln = int(s[i:j])
            out.append(s[j:j + ln])
            i = j + ln
        return out
    j = 0
    while j < len(s) and s[j].isdigit():
        j += 1
    if j:
        out.append(s[j:j + int(s[:j])])
    return out


def keys_for_symbol(name):
    keys = {name}
    if "__" in name and not name.startswith("__"):
        meth, rest = name.split("__", 1)
        quals = cw_qualifiers(rest)
        keys.add(meth)
        if quals:
            keys.add("_".join(quals + [meth]))
            keys.add(quals[-1] + "_" + meth)
    return keys


SYM_RX = re.compile(r'^(\S+) = (\.[\w.]+):0x([0-9A-Fa-f]+); // (.*)$')
AUTO = re.compile(r'^(fn|func|lbl|sub)_[0-9A-Fa-f]{8}$')


def read_symbols(path):
    """[(addr, name, size, type)] ordenada por dirección."""
    out = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        lines = fh.readlines()
    for line in lines:
        m = SYM_RX.match(line.strip())
        if not m or "puerto:" in m.group(4):
            continue
        size = re.search(r'size:0x([0-9A-Fa-f]+)', m.group(4))
        typ = re.search(r'type:(\w+)', m.group(4))
        out.append((int(m.group(3), 16), m.group(1), int(size.group(1), 16) if size else 0,
                    typ.group(1) if typ else ""))
    out.sort()
    return out


def load_symbols(path):
    index = collections.defaultdict(list)
    exact = collections.defaultdict(list)
    for addr, name, size, typ in read_symbols(path):
        exact[name].append((name, addr, size))
        if typ != "function":
            continue
        for k in keys_for_symbol(name):
            index[k.lower()].append((name, addr))
    index["__exact__"] = exact
    return index


class MkwNames:
    """Nombre del símbolo de MKW PAL que contiene una dirección."""

    def __init__(self, path):
        self.syms = [s for s in read_symbols(path) if s[0] >= 0x80000000]
        self.starts = [s[0] for s in self.syms]

    def at(self, addr, exact=False):
        i = bisect.bisect_right(self.starts, addr) - 1
        if i < 0:
            return None
        a, name, size, typ = self.syms[i]
        off = addr - a
        if off == 0 or (not exact and off < max(size, 1)):
            return name, off, size
        return None


def candidates_for(rname):
    base = re.sub(r'_[0-9A-Fa-f]{8}(_[A-Za-z]\w*)?$', "", rname)   # ..._801a961c_Cpu
    base = re.sub(r'^(HLE|Hle|hle)_', "", base)
    for _ in range(3):
        base = SUFFIX.sub("", base)
    out = [base]
    if "____" in base:                     # OS____InitMemoryProtection -> __OSInitMemoryProtection
        out.append("__" + base.replace("____", ""))
    if base.startswith("__") and "__" in base[2:]:   # __GX__FifoInit -> __GXFifoInit
        out.append("__" + base[2:].replace("__", ""))
    if "__" in base:                       # OS__SendMessage -> OSSendMessage
        out.append(base.replace("__", ""))
        out.append(base.replace("__", "_"))
    if base.startswith("OS_"):
        out.append("OS" + base[3:])
    if not base.startswith("_"):             # OSInitAudioSystem -> __OSInitAudioSystem
        out.append("__" + out[-1])
    return [c for i, c in enumerate(out) if c and c not in out[:i]]


def remap(regs, index, mkw=None):
    exact = index.get("__exact__", {})
    for r in regs:
        if MKW_ONLY.search(r["file"]):
            r["clase"], r["destino"] = "MKW", []
            continue
        found = []
        real = mkw.at(r["pal"], exact=True) if mkw else None
        if real and not AUTO.match(real[0]):
            r["mkw"] = real[0]
            hits = [h for h in exact.get(real[0], [])]
            if len(hits) == 1:
                found = [(hits[0][0], hits[0][1])]
                r["clave"] = real[0] + " (símbolo MKW)"
        for c in ([] if found else candidates_for(r["name"])):
            found = index.get(c.lower(), [])
            if found:
                r["clave"] = c
                break
        uniq = sorted(set(found), key=lambda x: x[1])
        r["destino"] = [{"name": n, "addr": "0x%08X" % a} for n, a in uniq]
        r["clase"] = "único" if len(uniq) == 1 else ("varios" if uniq else "sin nombre")
    return regs


def remap_gaddr(gaddrs, index, mkw):
    """Lleva cada MKW_GADDR al juego por el nombre real de MKW (función o variable)."""
    exact = index.get("__exact__", {})
    for g in gaddrs:
        g["destino"] = None
        if MKW_ONLY.search(g["file"]):
            g["clase"] = "MKW"
            continue
        hit = mkw.at(g["pal"]) if mkw else None
        if not hit:
            g["clase"] = "sin símbolo MKW" if mkw else "manual"
            continue
        name, off, _ = hit
        g["mkw"] = name + ("+0x%X" % off if off else "")
        if AUTO.match(name):
            g["clase"] = "MKW sin nombre"
            continue
        hits = exact.get(name, [])
        if len(hits) == 1 and (off == 0 or off < hits[0][2]):
            g["clase"] = "único"
            g["destino"] = hits[0][1] + off
        else:
            g["clase"] = "varios" if hits else "no en el juego"
    return gaddrs


def report(regs, gaddrs, juego="SOUP01"):
    by_file = collections.defaultdict(collections.Counter)
    for r in regs:
        by_file[r["file"]][r["clase"]] += 1
    tot = collections.Counter(r["clase"] for r in regs)
    g_mkw = sum(1 for g in gaddrs if MKW_ONLY.search(g["file"]))
    md = ["# Sustituciones nativas del runtime de WiiCompiled → %s" % juego, "",
          "| | Cantidad |", "|---|---:|"]
    for k in ("único", "varios", "sin nombre", "MKW"):
        md.append("| %s | %d |" % (k, tot[k]))
    md += ["| **total** | %d |" % len(regs), ""]
    gc = collections.Counter(g.get("clase", "manual") for g in gaddrs)
    md += ["Direcciones fijas `MKW_GADDR(...)`: %d (%d en archivos solo de MKW)." % (len(gaddrs), g_mkw), "",
           "| MKW_GADDR | Cantidad |", "|---|---:|"] + ["| %s | %d |" % kv for kv in sorted(gc.items())] + [""]
    md += [
           "## Por archivo", "", "| Archivo | único | varios | sin nombre | MKW |", "|---|---:|---:|---:|---:|"]
    for f in sorted(by_file):
        c = by_file[f]
        md.append("| `%s` | %d | %d | %d | %d |" % (f, c["único"], c["varios"], c["sin nombre"], c["MKW"]))
    md += ["", "## Sin nombre en el juego (revisar a mano)", "", "| Archivo | PAL | Nombre en el runtime |", "|---|---|---|"]
    for r in regs:
        if r["clase"] == "sin nombre":
            md.append("| `%s` | %08X | `%s` |" % (r["file"], r["pal"], r["name"]))
    return "\n".join(md) + "\n", tot


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("runtime", help="carpeta runtime/ (o runtime/src) de third_party/wiicompiled-tuna")
    ap.add_argument("symbols", help="symbols.txt del juego (config/SOUP01 o config/SOUE01 del decomp)")
    ap.add_argument("--juego", default="SOUP01")
    ap.add_argument("--mkw-symbols", help="symbols.txt de Mario Kart Wii PAL (doldecomp/mkw config/RMCP01)")
    ap.add_argument("--md")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    root = os.path.join(a.runtime, "src") if os.path.isdir(os.path.join(a.runtime, "src")) else a.runtime
    regs, gaddrs = scan_runtime(root)
    index = load_symbols(a.symbols)
    mkw = MkwNames(a.mkw_symbols) if a.mkw_symbols else None
    remap(regs, index, mkw)
    remap_gaddr(gaddrs, index, mkw)
    md, tot = report(regs, gaddrs, a.juego)
    print(md.split("## Por archivo")[0])
    if a.md:
        with open(a.md, "w", encoding="utf-8") as fh:
            fh.write(md)
    if a.json:
        for r in regs:
            r["pal"] = "%08X" % r["pal"]
        for g in gaddrs:
            g["pal"] = "%08X" % g["pal"]
            if g.get("destino") is not None:
                g["destino"] = "%08X" % g["destino"]
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump({"sustituciones": regs, "mkw_gaddr": gaddrs}, fh, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
