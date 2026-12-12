#!/usr/bin/env python3
"""Lleva los símbolos del decomp (SOUE01, EE. UU.) a TU disco europeo (SOUP01).

  ss_puerto_simbolos.py --dol <disco PAL>/sys/main.dol --rels <disco PAL>/files/rels.arc \\
      --ss-config third_party/ss/config/SOUE01 -o config/SOUP01

zeldaret/ss solo describe SOUE01. El código europeo es el mismo con
desplazamientos (selección de idioma, textos, PAL/60 Hz), así que no hace
falta el binario de EE. UU.:

* **RELs**: `config.yml` del decomp guarda el SHA-1 de cada REL de EE. UU. Si
  el REL de tu disco tiene el mismo SHA-1 es idéntico: sus símbolos (offsets
  relativos a cada sección) valen tal cual. Si no, se porta como el DOL.
* **DOL y RELs distintos**: se recorren las funciones de EE. UU. en orden con
  un desplazamiento. Una posición se da por buena si las 8 funciones
  siguientes terminan, en tu binario, justo en una instrucción final
  (`blr`, `bctr`, `b`, `rfi` o `trap`): que eso pase al azar 8 veces
  seguidas es prácticamente imposible. Si deja de cuadrar, se busca el nuevo
  desplazamiento cerca. Una función que cambió de tamaño queda como
  "redimensionada" (se mide su nuevo final), y una que no se encuentra queda
  fuera del mapa y se avisa.

Salida: una carpeta con el formato de config/SOUE01 (`symbols.txt` solo con
funciones, `splits.txt` con los rangos de código y `rels/<REL>/`), que
aceptan `ss_inventario.py` y `rel_prelink.py --ss-config`, más
`puerto.json` y `PUERTO.md` con cuántas funciones se confirmaron. Todo sale
de tu disco: se queda en tu PC (lo excluye .gitignore).
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import sys

def _lines(path):
    with open(path, encoding="utf-8") as fh:
        return fh.readlines()


import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import rel_prelink  # noqa: E402

SYM = re.compile(r'^(\S+) = (\.\w+):0x([0-9A-Fa-f]+); // type:function size:0x([0-9A-Fa-f]+)(.*)$')
TEXT = re.compile(r'^(\s+)(\.text|\.init)(\s+)start:0x([0-9A-Fa-f]+) end:0x([0-9A-Fa-f]+)(.*)$')
CHAIN = 8           # funciones seguidas que tienen que cuadrar
CHAIN_MIN = 7       # se tolera una (p. ej. una que acaba en un bl a OSPanic)
WINDOW_MAX = 0x10000  # búsqueda del nuevo desplazamiento, en bytes, a cada lado
LOOKAHEAD = 24      # funciones que se pueden saltar al buscar


def is_end(w):
    return (w in (0x4E800020, 0x4E800420, 0x4C000064, 0x7FE00008)
            or (w >> 26 == 18 and not w & 1))


class Section:
    """Código de tu binario: bytes y dirección (0 para secciones de REL)."""

    def __init__(self, data, base):
        self.data, self.base, self.end = data, base, base + len(data)
        w = np.frombuffer(bytes(data[:len(data) & ~3]), dtype=">u4").astype(np.uint32)
        self.term = ((w == 0x4E800020) | (w == 0x4E800420) | (w == 0x4C000064) | (w == 0x7FE00008)
                     | (((w >> 26) == 18) & ((w & 1) == 0)))

    def word(self, addr):
        if not self.base <= addr <= self.end - 4 or addr & 3:
            return None
        return struct.unpack_from(">I", self.data, addr - self.base)[0]

    def ends_at(self, addr):
        k = (addr - self.base) >> 2
        return not addr & 3 and 0 <= k < len(self.term) and bool(self.term[k])

    def hits(self, pos, deltas):
        """pos: finales (dir) de EE. UU.; deltas: desplazamientos -> matriz de aciertos."""
        k = (pos[:, None] + deltas[None, :] - self.base) >> 2
        ok = (k >= 0) & (k < len(self.term))
        return np.where(ok, self.term[np.clip(k, 0, max(0, len(self.term) - 1))], False)


def port_section(funcs, sec, delta0, file_starts=frozenset()):
    """funcs: [(dir, tam, clave)] de EE. UU. ordenadas; file_starts: inicios de
    archivo (splits.txt), que el enlazador alinea a 16. -> {clave: (dir, tam, estado)}"""
    out = {}
    n = len(funcs)
    addr = np.array([f[0] for f in funcs], dtype=np.int64)
    size = np.array([f[1] for f in funcs], dtype=np.int64)
    endpos = addr + size - 4
    sized = np.nonzero(size > 0)[0]
    last_end = [-(1 << 40)]   # final, en tu binario, de lo último colocado
    doubt = [-1]              # hasta esta función (sin incluir), colocación dudosa
    seg = [0]                 # dónde empezó el desplazamiento actual

    def chain(i, count):
        j0 = np.searchsorted(sized, i)
        return sized[j0:j0 + count]

    def ok(i, d):
        idx = chain(i, CHAIN)
        if not len(idx):
            return False
        g = int(sec.hits(endpos[idx], np.array([d], dtype=np.int64)).sum())
        return g >= min(CHAIN_MIN, len(idx))

    def search(i, d, desde=None, rapido=False):
        """Nuevo desplazamiento cerca de d que haga cuadrar la racha desde f_i.
        En rachas de funciones del mismo tamaño (getters de 16 bytes, p. ej.)
        varios desplazamientos cuadran: gana el que cuadra más funciones
        seguidas (hasta 512, donde los tamaños ya varían), y luego el más
        cercano; antes que todo, uno que no se monte sobre lo ya colocado."""
        idx = chain(i, CHAIN)
        if not len(idx):
            return None
        need = min(CHAIN_MIN, len(idx))
        for w in ((0x400, 0x4000) if rapido else (0x400, 0x4000, WINDOW_MAX)):
            ks = np.arange(-w, w + 4, 4, dtype=np.int64)
            ds = d + ks
            good = sec.hits(endpos[idx], ds).sum(axis=0) >= need
            if addr[i] % 16 == 0:
                # el 97 % de las funciones del DOL y el 99.7 % de las de los RELs
                # empiezan alineadas a 16: en tu disco también
                good &= (addr[i] + ds - sec.base) % 16 == 0
            if good.any():
                break
        else:
            return None
        ks, ds = ks[good], ds[good]
        if len(ds) == 1:
            return int(ds[0])
        lo = i if desde is None else desde
        lidx = sized[(sized >= lo) & (sized < i + 512)]
        H = sec.hits(endpos[lidx], ds)
        # largo de la racha que cuadra seguida (se tolera un fallo): el
        # desplazamiento bueno sigue cuadrando al acabar la racha de tamaños
        # iguales; uno corrido un "periodo" falla ahí mismo
        long = (np.cumsum(~H, axis=0) <= 1).sum(axis=0)
        # montarse sobre lo ya colocado solo desempata (no descarta: si algo se
        # colocó mal, no debe arrastrar el error al resto)
        overlap = (addr[i] + ds < last_end[0]).astype(np.int64)
        best = int(np.lexsort((np.abs(ks), -long, overlap))[0])
        # ¿desde qué función queda claro? la primera en la que el elegido
        # cuadra y ninguno de los otros: hasta ahí, "dudosa"
        others = np.delete(H, best, axis=1)
        clear = H[:, best] & ~others.any(axis=1)
        hit = np.nonzero(clear)[0]
        doubt[0] = int(lidx[hit[0]]) if len(hit) else int(lidx[-1]) + 1 if len(lidx) else i
        return int(ds[best])

    def put(key, a, s, st, i=None):
        if a is not None and st == "confirmada" and i is not None and i < doubt[0]:
            st = "dudosa"
        out[key] = (a, s, st)
        if a is not None and s:
            last_end[0] = max(last_end[0], a + s)

    def backmark(i, nd):
        """Al cambiar de desplazamiento en f_i: las funciones de antes que
        TAMBIÉN cuadran con el nuevo, y toda la racha de funciones del mismo
        tamaño que acaba justo antes, quedan dudosas (si se insertó o quitó una
        función en una racha así, solo con los finales no se sabe en qué punto
        de la racha fue)."""
        j = i - 1
        run = funcs[j][1] if j >= 0 else None
        in_run = True
        while j >= seg[0] and j >= 0:
            a, s, key = funcs[j]
            in_run = in_run and s == run
            cur = out.get(key)
            if not cur or cur[0] is None or not (in_run or ends(j, nd)):
                break
            if cur[2] in ("confirmada", "supuesta"):
                out[key] = (cur[0], cur[1], "dudosa")
            j -= 1

    def ends(i, dd):
        a, s, _ = funcs[i]
        return bool(s) and sec.ends_at(a + dd + s - 4)

    def place(i, nd, d):
        """Cambio de desplazamiento justo en f_i: ¿se movió su INICIO o su TAMAÑO?
        Si justo antes de la nueva posición hay una instrucción final o relleno
        (0), lo anterior terminó ahí (se insertó o quitó algo antes): f_i empieza
        en la nueva posición, siempre que respete su alineación (una función
        alineada a 16 en EE. UU. también lo está en tu disco). Si no, f_i creció
        o encogió."""
        a, s, key = funcs[i]
        before = sec.word(a + nd - 4)
        aligned = a % 16 != 0 or (a + nd - sec.base) % 16 == 0
        if i == 0 or before is None or ((before == 0 or is_end(before)) and aligned):
            put(key, a + nd, s, "confirmada" if ends(i, nd) else "supuesta", i)
            return
        ns = s + (nd - d)
        if s and ns > 0 and sec.ends_at(a + d + ns - 4):
            put(key, a + d, ns, "redimensionada")
        else:
            put(key, None, s, "sin mapear")

    d = delta0
    if not ok(0, d):
        nd = search(0, d)
        d = nd if nd is not None else d
    i = 0
    while i < n:
        a, s, key = funcs[i]
        if ends(i, d):
            put(key, a + d, s, "confirmada", i)       # sigue la racha verificada
            i += 1
            continue
        if i + 1 >= n or ok(i + 1, d):
            # solo falla f_i: no acaba en blr/b (p. ej. termina en un bl a OSPanic)
            put(key, a + d, s, "supuesta")
            i += 1
            continue
        # el desplazamiento cambia en f_i o justo antes (f_i también desempata)
        nd = search(i + 1, d, desde=i)
        if nd is not None:
            backmark(i, nd)
            place(i, nd, d)
            d, seg[0] = nd, i
            i += 1
            continue
        for j in range(i + 2, min(n, i + LOOKAHEAD)):
            nd = search(j, d, rapido=True)
            if nd is not None:
                backmark(i, nd)
                for k in range(i, j):
                    put(funcs[k][2], None, funcs[k][1], "sin mapear")
                i, d, seg[0] = j, nd, j
                break
        else:
            put(key, None, s, "sin mapear")
            i += 1
    return out


# ------------------------------------------------------------- lectura --
def read_funcs(path):
    """-> {sección: [(dir, tam, clave)]} y la línea original de cada clave."""
    secs, lines = {}, {}
    # la clave es el número de línea: hay ~850 nombres repetidos (funciones locales)
    for k, line in enumerate(_lines(path)):
        m = SYM.match(line.rstrip("\n"))
        if m:
            secs.setdefault(m[2], []).append((int(m[3], 16), int(m[4], 16), k))
            lines[k] = m
    for v in secs.values():
        v.sort()
    return secs, lines


def write_symbols(path, lines, ported, order):
    with open(path, "w", encoding="utf-8") as fh:
        for name in order:
            m = lines[name]
            addr, size, st = ported[name]
            if addr is None:
                continue
            # lo que no está confirmado lo marca: ss_inventario no lo sustituye en nativo
            tag = "" if st == "confirmada" else f" puerto:{st}"
            fh.write(f"{m[1]} = {m[2]}:0x{addr:08X}; // type:function size:0x{size:X}{m[5]}{tag}\n")


def write_splits(src, dst, funcs_by_sec, ported, keep_data=False):
    """Rangos .text/.init movidos con el desplazamiento de la función más cercana."""
    table = {}
    for sec, fl in funcs_by_sec.items():
        pts = [(a, ported[nm][0] - a) for a, _s, nm in fl if ported[nm][0] is not None]
        table[sec] = pts

    def shift(sec, addr):
        pts = table.get(sec) or []
        if not pts:
            return None
        lo, hi = 0, len(pts) - 1
        while lo < hi:  # última función con dir <= addr
            mid = (lo + hi + 1) // 2
            if pts[mid][0] <= addr:
                lo = mid
            else:
                hi = mid - 1
        return addr + pts[lo][1]

    with open(src, encoding="utf-8") as fi, open(dst, "w", encoding="utf-8") as fo:
        for line in fi:
            m = TEXT.match(line.rstrip("\n"))
            if m:
                s, e = int(m[4], 16), int(m[5], 16)
                ns, ne = shift(m[2], s), shift(m[2], max(s, e - 4))
                if ns is None or ne is None:
                    continue
                fo.write(f"{m[1]}{m[2]}{m[3]}start:0x{ns:08X} end:0x{ne + 4:08X}{m[6]}\n")
            elif re.match(r'^\s+(\.\w+|extab\w*)\s+start:', line):
                # datos: no se portan (el traductor y el HLE usan funciones). En los
                # RELs se dejan como en EE. UU. (offsets dentro de su sección): solo
                # sirven para que ss_inventario mida el tamaño aproximado
                if keep_data:
                    fo.write(line)
            else:
                fo.write(line)


def file_starts(splits_path):
    out = set()
    for line in _lines(splits_path):
        m = TEXT.match(line.rstrip("\n"))
        if m:
            out.add(int(m[4], 16))
    return frozenset(out)


def rel_hashes(cfg):
    out, obj = {}, None
    for line in _lines(os.path.join(cfg, "config.yml")):
        m = re.match(r'\s*-?\s*object:\s*\S*rels\.arc:rels/(\S+)\.rel', line)
        if m:
            obj = m[1]
            continue
        m = re.match(r'\s+hash:\s*([0-9a-f]{40})', line)
        if m and obj:
            out[obj] = m[1]
            obj = None
    return out


def dol_code(dol_bytes):
    d = rel_prelink.Dol(dol_bytes)
    segs = [(d.addrs[i], d.offs[i], d.sizes[i]) for i in range(7) if d.sizes[i]]
    segs.sort()
    return [Section(dol_bytes[o:o + s], a) for a, o, s in segs]


# ---------------------------------------------------------------- main --
def port(dol_bytes, rels, cfg, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    stats = {"dol": {}, "rels_identicos": 0, "rels_portados": 0, "rels_sin_config": [], "rels": {}}
    # DOL
    funcs, lines = read_funcs(os.path.join(cfg, "symbols.txt"))
    code = dol_code(dol_bytes)
    ported = {}
    for sec_name in (".init", ".text"):
        fl = funcs.get(sec_name, [])
        if not fl or not code:
            continue
        # el segmento de código de tu DOL que empieza más cerca (.init en 0x80004000, .text después)
        sec = min(code, key=lambda c: abs(c.base - fl[0][0]))
        ported.update(port_section(fl, sec, sec.base - fl[0][0], file_starts(os.path.join(cfg, "splits.txt"))))
    order = [nm for _sec, fl in funcs.items() for _a, _s, nm in fl]
    for nm in order:
        st = ported.get(nm, (None, 0, "sin mapear"))[2]
        stats["dol"][st] = stats["dol"].get(st, 0) + 1
        ported.setdefault(nm, (None, 0, "sin mapear"))
    write_symbols(os.path.join(out_dir, "symbols.txt"), lines, ported, sorted(order, key=lambda n: (
        ported[n][0] if ported[n][0] is not None else 1 << 40)))
    write_splits(os.path.join(cfg, "splits.txt"), os.path.join(out_dir, "splits.txt"), funcs, ported)
    stats["dol_sin_mapear"] = [lines[n][1] for n in order if ported[n][0] is None][:50]


    hashes = rel_hashes(cfg)
    for r in rels:
        src = os.path.join(cfg, "rels", r.name)
        dst = os.path.join(out_dir, "rels", r.name)
        if not os.path.isdir(src):
            stats["rels_sin_config"].append(r.name)
            continue
        if hashlib.sha1(bytes(r.data)).hexdigest() == hashes.get(r.name):
            shutil.copytree(src, dst, dirs_exist_ok=True)
            stats["rels_identicos"] += 1
            continue
        stats["rels_portados"] += 1
        os.makedirs(dst, exist_ok=True)
        rf, rl = read_funcs(os.path.join(src, "symbols.txt"))
        names = []
        for line in _lines(os.path.join(src, "splits.txt")):
            m = re.match(r'\s+(\.\w+)\s+type:', line)
            if m:
                names.append(m[1])
            elif names and line.strip() and not line[0].isspace():
                break
        real = [i for i, (_o, size, _e, _b) in enumerate(r.sections) if size]
        if len(real) == len(names):
            secmap = list(zip(names, real))
        else:  # al menos el código: .text = la primera sección ejecutable
            secmap = [(".text", i) for i in real if r.sections[i][2]][:1]
        rp = {}
        for sec_name, idx in secmap:
            off, size, exe, bss = r.sections[idx]
            if sec_name in rf and exe:
                rp.update(port_section(rf[sec_name], Section(bytes(r.data[off:off + size]), 0), 0,
                                       file_starts(os.path.join(src, "splits.txt"))))
        st = {}
        allnames = [nm for fl in rf.values() for _a, _s, nm in fl]
        for nm in allnames:
            rp.setdefault(nm, (None, 0, "sin mapear"))
            st[rp[nm][2]] = st.get(rp[nm][2], 0) + 1
        stats["rels"][r.name] = st
        write_symbols(os.path.join(dst, "symbols.txt"), rl, rp,
                      sorted(allnames, key=lambda n: (rl[n][2], rp[n][0] if rp[n][0] is not None else 1 << 40)))
        write_splits(os.path.join(src, "splits.txt"), os.path.join(dst, "splits.txt"), rf, rp, keep_data=True)
    with open(os.path.join(out_dir, "puerto.json"), "w", encoding="utf-8") as fh:
        json.dump(stats, fh, indent=1, ensure_ascii=False)
    return stats


def report(stats, path):
    tot = {}
    for st in stats["rels"].values():
        for k, v in st.items():
            tot[k] = tot.get(k, 0) + v
    def row(name, d):
        n = sum(d.values()) or 1
        good = d.get("confirmada", 0)
        return (f"| {name} | {sum(d.values())} | {d.get('confirmada', 0)} | {d.get('redimensionada', 0)} | "
                f"{d.get('supuesta', 0)} | {d.get('dudosa', 0)} | {d.get('sin mapear', 0)} | {100 * good / n:.1f} % |")
    lines = ["# Símbolos de SOUE01 llevados a SOUP01", "",
             "| Parte | Funciones | Confirmadas | Redimensionadas | Supuestas | Dudosas | Sin mapear | Seguras |",
             "|---|---:|---:|---:|---:|---:|---:|---:|", row("DOL", stats["dol"]), row("RELs distintos", tot), "",
             f"RELs idénticos a los de EE. UU. (mismo SHA-1, símbolos tal cual): **{stats['rels_identicos']}**. "
             f"RELs portados: {stats['rels_portados']}.", "",
             "*Supuestas*: dentro de una racha que cuadra, pero su propio final no es una instrucción final "
             "(suele ser una función que acaba llamando a algo que no vuelve). *Dudosas*: en una racha de "
             "funciones del mismo tamaño donde se insertó o quitó algo; solo con los finales no se sabe dónde. "
             "*Sin mapear*: no salen en el MAP; el traductor las encuentra por su cuenta y quedan sin nombre.", "",
             "En `symbols.txt` todo lo que no está confirmado lleva `puerto:<estado>`, y `ss_inventario.py` "
             "no lo sustituye en nativo: se traduce, que es más lento pero no rompe nada.", ""]
    if stats["rels_sin_config"]:
        lines.append("RELs de tu disco que el decomp no conoce: " + ", ".join(stats["rels_sin_config"]))
    if stats["dol_sin_mapear"]:
        lines += ["", "Primeras funciones del DOL sin mapear: " + ", ".join(f"`{n}`" for n in stats["dol_sin_mapear"][:20])]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return "\n".join(lines[:6])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dol", required=True, help="main.dol de tu disco europeo")
    ap.add_argument("--rels", required=True, help="rels.arc de tu disco europeo (o carpeta con .rel)")
    ap.add_argument("--ss-config", required=True, help="<zeldaret/ss>/config/SOUE01")
    ap.add_argument("-o", "--salida", default="config/SOUP01")
    a = ap.parse_args()
    with open(a.dol, "rb") as fh:
        dol = fh.read()
    try:
        rels = rel_prelink.load_rels(a.rels)
    except rel_prelink.RelError as e:
        sys.exit(f"ss_puerto_simbolos: {e}")
    stats = port(dol, rels, a.ss_config, a.salida)
    print(report(stats, os.path.join(a.salida, "PUERTO.md")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
