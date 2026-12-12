#!/usr/bin/env python3
"""Encuentra en Skyward Sword las direcciones fijas (MKW_GADDR) del runtime de
WiiCompiled que no salen por nombre, usando las REFERENCIAS del código.

  xref_gaddr.py --workspace <tuna-kart>/third_party/wiicompiled-tuna \\
                --mkw-dol <disco de MKW extraído o main.dol> --mkw-symbols third_party/mkw/config/RMCP01/symbols.txt \\
                --dol /mnt/c/juegos/SOUP01/DATA --symbols config/SOUP01/symbols.txt \\
                --json xref.json [--md xref.md]

Copiado del port de Super Mario Galaxy 2 de Tuna (tools/galaxy2/xref_gaddr.py).
En el disco europeo los símbolos portados solo traen funciones: las
variables del SDK salen todas por este método (el código del SDK es casi
igual en los dos juegos).

Idea: una variable del SDK sin nombre (p. ej. lbl_80386B38, un registro de
VI) la usa alguna función que SÍ tiene nombre en los dos juegos (VIInit…).
Se busca en el main.dol de MKW qué instrucción de esa función forma la
dirección (lis/addi, lis+carga, o r13/r2 + desplazamiento); en la función
del mismo nombre del juego se mira la instrucción equivalente y se calcula la
dirección que forma allí. Cada referencia es un voto:

  alta   todas las referencias coinciden y al menos una viene de una
         función del mismo tamaño (posición de instrucción idéntica)
  media  coinciden, pero solo por orden de aparición en funciones de
         distinto tamaño
  baja   votos repartidos: no se aplica

También busca el valor de mem1ArenaLo (MKW PAL 0x80399180) por el mismo
método en OSInit, para los datos de arranque del juego.

Tu disco de MKW puede ser de cualquier región: las direcciones PAL del
runtime se convierten con su propio guest_versions.inc.
"""
import argparse
import bisect
import difflib
import hashlib
import collections
import json
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hle_remap  # noqa: E402

ARENA_PAL = 0x80399180
REGION_OF = {"E": "NtscU", "J": "NtscJ", "P": "Pal"}
RANGE_RX = re.compile(r'MKW_REGION_RANGE\(\s*(\w+)\s*,\s*([0-9A-Fa-f]{8})\s*,\s*([0-9A-Fa-f]{8})\s*,\s*(-?\w+)\s*\)')


# ------------------------------------------------------------ utilidades --
def _read(path, mode="r"):
    if "b" in mode:
        with open(path, "rb") as fh:
            return fh.read()
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def find_dol(path):
    if os.path.isfile(path):
        return path, None
    for base in ("", "DATA"):
        p = os.path.join(path, base, "sys", "main.dol")
        if os.path.isfile(p):
            bb = os.path.join(path, base, "sys", "boot.bin")
            gid = _read(bb, "rb")[:6].decode("ascii", "replace") if os.path.isfile(bb) else None
            return p, gid
    raise SystemExit("%s: no encuentro main.dol" % path)


class Dol:
    def __init__(self, data):
        offs = struct.unpack_from(">18I", data, 0)
        addrs = struct.unpack_from(">18I", data, 0x48)
        sizes = struct.unpack_from(">18I", data, 0x90)
        self.data, self.secs = data, [(a, s, o) for o, a, s in zip(offs, addrs, sizes) if s]

    def words(self, addr, size, clip=False):
        for a, s, o in self.secs:
            if a <= addr and (addr + size <= a + s or (clip and addr < a + s)):
                size = min(size, a + s - addr)
                b = self.data[o + addr - a:o + addr - a + size]
                return [w for (w,) in struct.iter_unpack(">I", b[:len(b) & ~3])]
        return None


def load_ranges(path, region):
    out = []
    for m in RANGE_RX.finditer(_read(path)):
        if m.group(1) == region:
            out.append((int(m.group(2), 16), int(m.group(3), 16), int(m.group(4), 0)))
    out.sort()
    return out


def pal_to(ranges, pal, region):
    if region == "Pal":
        return pal
    i = bisect.bisect_right([r[0] for r in ranges], pal) - 1
    if i >= 0 and ranges[i][0] <= pal <= ranges[i][1]:
        return pal + ranges[i][2]
    return None


def sda_bases(words):
    regs = {}
    for w in words:
        op, rd, ra, imm = w >> 26, (w >> 21) & 31, (w >> 16) & 31, w & 0xFFFF
        simm = imm - 0x10000 if imm & 0x8000 else imm
        if op == 15:
            base = 0 if ra == 0 else regs.get(ra)
            if base is not None:
                regs[rd] = (base + (imm << 16)) & 0xFFFFFFFF
        elif op == 14:
            base = 0 if ra == 0 else regs.get(ra)
            if base is not None:
                regs[rd] = (base + simm) & 0xFFFFFFFF
        elif op == 24 and rd in regs:
            regs[ra] = regs[rd] | imm
    return regs.get(13), regs.get(2)


# D-form que calculan una dirección a partir de rA + d
MEM_OPS = set(range(32, 56)) | {14}


def refs_in(words, r13, r2):
    """[(índice, dirección)] de direcciones absolutas que forma la función."""
    hi, out = {}, []
    for i, w in enumerate(words):
        op, rd, ra, imm = w >> 26, (w >> 21) & 31, (w >> 16) & 31, w & 0xFFFF
        simm = imm - 0x10000 if imm & 0x8000 else imm
        if op == 15 and ra == 0:                       # lis rD, hi
            hi[rd] = imm << 16
            continue
        if op in MEM_OPS or op == 24:
            if op == 24:                               # ori rA, rS, lo
                src, dst, ea = rd, ra, None
                if src in hi:
                    ea = (hi[src] | imm) & 0xFFFFFFFF
            else:
                src, dst = ra, rd
                ea = None
                if src in hi:
                    ea = (hi[src] + simm) & 0xFFFFFFFF
                elif src == 13 and r13:
                    ea = (r13 + simm) & 0xFFFFFFFF
                elif src == 2 and r2:
                    ea = (r2 + simm) & 0xFFFFFFFF
            if ea is not None and 0x80000000 <= ea < 0x81800000:
                out.append((i, ea))
            # una carga/addi sobrescribe su destino (los almacenes no)
            if op in (14, 24) or 32 <= op <= 35 or 40 <= op <= 43 or 48 <= op <= 51:
                hi.pop(dst, None)
        elif op == 31 or op == 21:
            hi.pop((w >> 16) & 31 if op == 31 else rd, None)
    return out


def read_syms(path):
    return [s for s in hle_remap.read_symbols(path) if s[3] == "function" and s[0] >= 0x80000000]


# ---------------------------------------------------------- transferencia --
RELOC_D_OPS = set(range(32, 56)) | {14, 24, 25}


def normalize_words(words):
    """Bytes de una función sin lo que cambia entre juegos (destinos de saltos,
    direcciones absolutas). De tools/galaxy2/symdiff.py de Tuna."""
    out = []
    for w in words:
        op = w >> 26
        if op == 18:            # b / bl
            w &= 0xFC000003
        elif op == 16:          # bc
            w &= 0xFFFF0003
        elif op == 15:          # addis / lis: siempre hi16
            w &= 0xFFFF0000
        elif op in RELOC_D_OPS and ((w >> 16) & 31) not in (1, 0 if op == 14 else 1):
            w &= 0xFFFF0000     # rA=r1: pila; addi rA=0 es li (constante, no reloc)
        out.append(w)
    return out


def fn_hash(words):
    return hashlib.sha1(struct.pack(">%dI" % len(words), *normalize_words(words))).hexdigest()


def build_pairs(mkw, dst):
    """Funciones de MKW con su par en el juego: por nombre único o, si no, por
    bytes normalizados idénticos (único en ambos lados, >= 32 bytes).
    -> [(etiqueta, pal, addr_mkw, size_mkw, addr_juego, size_juego, método)]"""
    mkw_dol, mkw_syms, mkw_conv, _ = mkw
    dst_dol, dst_syms, _ = dst
    dst_by_name = collections.defaultdict(list)
    for a, n, sz, _ in dst_syms:
        dst_by_name[n].append((a, sz))
    dst_hash = collections.defaultdict(list)
    for a, n, sz, _ in dst_syms:
        if sz >= 0x20:
            w = dst_dol.words(a, sz)
            if w:
                dst_hash[(fn_hash(w), sz)].append(a)
    mkw_hash = collections.Counter()
    cache = {}
    for pal, name, sz, _ in mkw_syms:
        addr = mkw_conv(pal)
        w = mkw_dol.words(addr, sz) if addr and sz else None
        if w:
            cache[pal] = (addr, w)
            if sz >= 0x20:
                mkw_hash[(fn_hash(w), sz)] += 1
    pairs = []
    for pal, name, sz, _ in mkw_syms:
        if pal not in cache:
            continue
        addr, w = cache[pal]
        named = dst_by_name.get(name, []) if not hle_remap.AUTO.match(name) else []
        if len(named) == 1:
            pairs.append((name, pal, addr, sz, named[0][0], named[0][1], "nombre"))
            continue
        if sz >= 0x20:
            key = (fn_hash(w), sz)
            if mkw_hash[key] == 1 and len(dst_hash.get(key, [])) == 1:
                pairs.append((name, pal, addr, sz, dst_hash[key][0], sz, "bytes"))
    return propagate_calls(pairs, mkw, dst, cache)


def bl_targets(words, addr):
    out = []
    for i, w in enumerate(words):
        if w >> 26 == 18 and (w & 3) == 1:
            li = w & 0x03FFFFFC
            if li & 0x02000000:
                li -= 0x04000000
            out.append((addr + 4 * i + li) & 0xFFFFFFFF)
    return out


def propagate_calls(pairs, mkw, dst, cache, rounds=6):
    """Si F (MKW) y F' (el juego) son la misma función y llaman al mismo número
    de funciones, la k-ésima llamada de F y la de F' son también la misma.
    Se repite hasta que no aparezcan pares nuevos; un conflicto anula el par."""
    mkw_dol, mkw_syms, _, _ = mkw
    dst_dol, dst_syms, _ = dst
    by_conv = {}
    for pal, name, sz, _ in mkw_syms:
        if pal in cache:
            by_conv[cache[pal][0]] = (pal, name, sz)
    dst_size = {a: sz for a, _, sz, _ in dst_syms}
    m2s = {p[2]: p[4] for p in pairs}
    s_used = set(m2s.values())
    bad, inferred = set(), set()
    frontier = list(pairs)
    out = list(pairs)
    for _ in range(rounds):
        new = []
        for name, pal, addr, sz, sa, ss, how in frontier:
            mw = mkw_dol.words(addr, sz)
            sw = dst_dol.words(sa, ss)
            if not mw or not sw:
                continue
            mt, st = bl_targets(mw, addr), bl_targets(sw, sa)
            # alinear las dos listas de llamadas: las ya emparejadas hacen de
            # anclas y los huecos de igual longitud se emparejan en orden
            mtok = [("K", m2s[a]) if a in m2s else ("U",) for a in mt]
            stok = [("K", b) if b in s_used else ("U",) for b in st]
            cand = []
            for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, mtok, stok, autojunk=False).get_opcodes():
                if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
                    cand += [(mt[i], st[j]) for i, j in zip(range(i1, i2), range(j1, j2))
                             if mtok[i] == ("U",) and stok[j] == ("U",)]
            for a, b in cand:
                if a in bad or a not in by_conv or b not in dst_size:
                    continue
                if a in m2s:
                    if m2s[a] != b and a in inferred:
                        bad.add(a)      # solo se anulan pares deducidos, nunca los de nombre/bytes
                    continue
                if b in s_used:
                    continue
                tpal, tname, tsz = by_conv[a]
                m2s[a] = b
                s_used.add(b)
                inferred.add(a)
                new.append((tname, tpal, a, tsz, b, dst_size[b], "llamadas"))
        if not new:
            break
        out += new
        frontier = new
    return [p for p in out if not (p[6] == "llamadas" and p[2] in bad)]


def transfer(targets, pairs, mkw, dst):
    """targets: {clave: dirección en el DOL de MKW (ya en su región)}."""
    mkw_dol, _, _, mkw_r = mkw
    dst_dol, _, dst_r = dst
    want = set(targets.values())
    hits = collections.defaultdict(list)
    for name, pal, addr, size, sa, ss, _ in pairs:
        refs = refs_in(mkw_dol.words(addr, size) or [], *mkw_r)
        for k, (idx, ea) in enumerate(refs):
            if ea in want:
                hits[ea].append((name, size, idx, k, len(refs), sa, ss))
    result = {}
    for key, ea in targets.items():
        votes, src = collections.Counter(), collections.defaultdict(set)
        same_size = set()
        for name, size, idx, k, nref, sa, ss in hits.get(ea, []):
            sw = dst_dol.words(sa, ss)
            if not sw:
                continue
            srefs = refs_in(sw, *dst_r)
            if ss == size:
                cand = [e for i, e in srefs if i == idx]
            elif len(srefs) == nref:
                cand = [srefs[k][1]]
            else:
                cand = []
            for c in cand:
                votes[c] += 1
                src[c].add(name)
                if ss == size:
                    same_size.add(c)
        if not votes:
            result[key] = {"clase": "sin referencias"}
            continue
        best, n = votes.most_common(1)[0]
        total = sum(votes.values())
        if n == total:
            conf = "alta" if best in same_size else "media"
        elif n >= 4 and n >= 0.8 * total:
            conf = "media"            # mayoría clara (las otras suelen ser registros reutilizados)
        else:
            conf = "baja"
        result[key] = {"destino": "%08X" % best, "votos": n, "total": total, "confianza": conf,
                       "funciones": sorted(src[best])[:6]}
    return result


def neighbours(res, window=0x100):
    """Una dirección con votos repartidos se acepta si su desplazamiento
    MKW->juego es exactamente el de una vecina ya fiable (misma sección)."""
    good = [(int(k, 16), int(v["destino"], 16) - int(k, 16)) for k, v in res.items()
            if re.fullmatch(r"[0-9A-F]{8}", k) and v.get("confianza") in ("alta", "media")]
    for k, v in res.items():
        if not re.fullmatch(r"[0-9A-F]{8}", k) or v.get("confianza") != "baja":
            continue
        pal, delta = int(k, 16), int(v["destino"], 16) - int(k, 16)
        if any(abs(p - pal) <= window and d == delta for p, d in good):
            v["confianza"] = "media"
            v["via"] = "vecinas con el mismo desplazamiento"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--mkw-dol", required=True)
    ap.add_argument("--mkw-symbols", required=True)
    ap.add_argument("--mkw-region", choices=["E", "P", "J"], help="región de TU disco de MKW (si no, de boot.bin)")
    ap.add_argument("--dol", required=True, help="tu disco de Skyward Sword extraído (o su main.dol)")
    ap.add_argument("--symbols", required=True, help="config/SOUP01/symbols.txt")
    ap.add_argument("--json", required=True)
    ap.add_argument("--md")
    a = ap.parse_args(argv)
    rt = os.path.join(a.workspace, "runtime")
    mkw_path, gid = find_dol(a.mkw_dol)
    letter = a.mkw_region or (gid[3] if gid and gid.startswith("RMC") else None)
    if letter not in REGION_OF:
        raise SystemExit("no sé la región del disco de MKW: usa --mkw-region E|P|J")
    region = REGION_OF[letter]
    ranges = load_ranges(os.path.join(rt, "include", "guest_abi", "guest_versions.inc"), region)
    conv = lambda pal: pal_to(ranges, pal, region)  # noqa: E731
    dst_path, _ = find_dol(a.dol)
    mkw_dol, dst_dol = Dol(_read(mkw_path, "rb")), Dol(_read(dst_path, "rb"))
    mkw_syms, dst_syms = read_syms(a.mkw_symbols), read_syms(a.symbols)

    def init_regs(dol, syms, convf):
        """r13/r2: primero por el punto de entrada (__start llama primero a
        __init_registers; no depende de la región), luego por símbolos."""
        entry = struct.unpack_from(">I", dol.data, 0xE0)[0]
        head = dol.words(entry, 0x40, clip=True) if entry else None
        for i, w in enumerate(head or []):
            if w >> 26 == 18 and (w & 3) == 1:                  # bl relativo
                li = w & 0x03FFFFFC
                if li & 0x02000000:
                    li -= 0x04000000
                body = dol.words((entry + 4 * i + li) & 0xFFFFFFFF, 0x90, clip=True)
                r13, r2 = sda_bases(body or [])
                if r13 and r2:
                    return r13, r2
                break
        for s in syms:
            if s[1] == "__init_registers":
                for addr in (convf(s[0]), s[0]):
                    w = dol.words(addr, s[2] or 0x90, clip=True) if addr else None
                    r13, r2 = sda_bases(w or [])
                    if r13 and r2:
                        return r13, r2
        raise SystemExit("no encontré r13/r2 (__init_registers) en el main.dol")

    mkw_r = init_regs(mkw_dol, mkw_syms, conv)
    dst_r = init_regs(dst_dol, dst_syms, lambda x: x)
    # qué falta: lo que hle_remap no resolvió por nombre
    regs, gaddrs = hle_remap.scan_runtime(os.path.join(rt, "src"))
    index = hle_remap.load_symbols(a.symbols)
    hle_remap.remap_gaddr(gaddrs, index, hle_remap.MkwNames(a.mkw_symbols))
    targets, notes = {}, {}
    for g in gaddrs:
        if g.get("clase") in ("único", "MKW") or "%08X" % g["pal"] in targets:
            continue
        pal = g["pal"]
        conv_addr = conv(pal)
        if conv_addr is None:
            notes["%08X" % pal] = "sin equivalente en la región del disco de MKW"
            continue
        targets["%08X" % pal] = conv_addr
    # mem1ArenaLo de TU región de MKW: el runtime lo trae en kFacts
    facts = _read(os.path.join(rt, "include", "guest_abi", "guest_region.h"))
    fm = {m.group(1): int(m.group(2), 16) for m in
          re.finditer(r'\{"RMC(\w)01",\s*\'\w\',\s*0x[0-9A-Fa-f]+u,\s*\d+u,\s*0x([0-9A-Fa-f]+)u', facts)}
    arena = fm.get(letter) if letter in fm else conv(ARENA_PAL)
    if arena is not None:
        targets["ARENA_LO"] = arena
    # variables sin referencia directa (lbl_X+off): se busca la base del símbolo
    mkwn = hle_remap.MkwNames(a.mkw_symbols)
    bases = {}
    for key in list(targets):
        if key == "ARENA_LO":
            continue
        h = mkwn.at(int(key, 16))
        if h and h[1]:
            base_pal = int(key, 16) - h[1]
            if conv(base_pal) is not None:
                bases[key] = (h[1], "BASE_%08X" % base_pal)
                targets["BASE_%08X" % base_pal] = conv(base_pal)
    mkw_t, dst_t = (mkw_dol, mkw_syms, conv, mkw_r), (dst_dol, dst_syms, dst_r)
    pairs = build_pairs(mkw_t, dst_t)
    res = transfer(targets, pairs, mkw_t, dst_t)
    for key, (off, bkey) in bases.items():
        if res.get(key, {}).get("clase") == "sin referencias" and "destino" in res.get(bkey, {}):
            b = res[bkey]
            res[key] = dict(b, destino="%08X" % (int(b["destino"], 16) + off), via="base+0x%X" % off)
    res = {k: v for k, v in res.items() if not k.startswith("BASE_")}
    neighbours(res)
    for k in list(res):                      # lo que es de Mario Kart y no tiene equivalente
        if re.fullmatch(r"[0-9A-F]{8}", k) and "destino" not in res[k]:
            pal = int(k, 16)
            h = mkwn.at(pal)
            if pal >= 0x80400000:
                res[k] = {"clase": "MKW: fuera del main.dol (StaticR o montón)"}
    # sustituciones sin nombre en el juego: su par por bytes
    over = {}
    for name, pal, addr, size, sa, ss, how in pairs:
        if how in ("bytes", "llamadas"):
            over["%08X" % pal] = {"destino": "%08X" % sa, "mkw": name, "por": how}
    res["__funciones_por_bytes__"] = over
    for k, v in notes.items():
        res[k] = {"clase": v}
    funcs = res.pop("__funciones_por_bytes__")
    with open(a.json, "w", encoding="utf-8") as fh:
        json.dump(dict(res, __funciones_por_bytes__=funcs), fh, ensure_ascii=False, indent=1)
    cnt = collections.Counter(v.get("confianza", v.get("clase")) for v in res.values())
    md = ["# MKW_GADDR → Skyward Sword por referencias", "",
          "Pares de funciones MKW↔Skyward Sword: %d por nombre, %d por bytes idénticos, %d por llamadas." % (
              sum(1 for p in pairs if p[6] == "nombre"), sum(1 for p in pairs if p[6] == "bytes"),
              sum(1 for p in pairs if p[6] == "llamadas")), "",
          "| Resultado | Cantidad |", "|---|---:|"]
    md += ["| %s | %d |" % kv for kv in sorted(cnt.items())]
    md += ["", "| MKW PAL | Skyward Sword | Confianza | Votos | Funciones |", "|---|---|---|---|---|"]
    for k in sorted(res):
        v = res[k]
        md.append("| %s | %s | %s | %s | %s |" % (k, v.get("destino", "—"), v.get("confianza", v.get("clase")),
                                                  "%s/%s" % (v["votos"], v["total"]) if "votos" in v else "",
                                                  ", ".join(v.get("funciones", []))))
    text = "\n".join(md) + "\n"
    print("\n".join(md[:12]))
    if a.md:
        with open(a.md, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
