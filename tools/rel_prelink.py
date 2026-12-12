#!/usr/bin/env python3
"""Pre-enlaza los RELs de Skyward Sword en direcciones FIJAS para que el
traductor los vea como parte del main.dol (sin cargador dinámico).

  rel_prelink.py --dol <disco>/sys/main.dol --rels <disco>/files/rels.arc -o salida/
                 [--ss-config <zeldaret/ss>/config/SOUE01] [--ventana 0x81800000:0x82400000]

En la Wii, dDyl/DynamicModuleControl lee cada REL de rels.arc a un montículo
y OSLink aplica sus reubicaciones en una dirección distinta cada vez. Un
recompilador estático necesita direcciones fijas, así que aquí:

* cada REL recibe su sitio en una ventana contigua por ENCIMA de MEM1
  (0x81800000-0x82400000 por omisión): primero el código de los 636 módulos
  y luego sus datos, rodata, ctors/dtors, bss y una copia del encabezado
  "ya enlazado" (lo que DynamicModuleControl lee del módulo);
* el código queda a menos de 32 MiB del DOL: los `bl` (REL24) hacia el DOL y
  entre módulos se codifican de verdad y el traductor los convierte en
  llamadas estáticas directas (sin buscar en el registro de funciones);
* se aplican TODAS las reubicaciones una vez, en la PC.

Escribe en la salida (todo derivado de TU disco: no se sube a ningún sitio):
  main_rels.dol   el main.dol + 1 segmento de código + 1 de datos con los RELs
  rel_slots.json  por módulo: dirección de cada sección, bss a limpiar al
                  enlazar, prolog/epilog/unresolved y el encabezado enlazado
  MAP_rels.txt    "%08x nombre" de las funciones de los RELs (con --ss-config),
                  en el formato del MAP.txt de WiiCompiled

En el runtime, tuna_rel sustituye do_load/do_link/do_unlink/do_unload de
DynamicModuleControl: cargar = apuntar al encabezado fijo; enlazar = poner a
cero el bss del módulo y llamar a su prolog (traducido). Ver
docs/ARQUITECTURA.md.
"""
import argparse
import json
import os
import re
import struct
import sys

def _lines(path):
    with open(path, encoding="utf-8") as fh:
        return fh.readlines()


sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from tunacook import lz, u8  # noqa: E402

R_PPC_NONE, R_PPC_ADDR32, R_PPC_ADDR24, R_PPC_ADDR16 = 0, 1, 2, 3
R_PPC_ADDR16_LO, R_PPC_ADDR16_HI, R_PPC_ADDR16_HA = 4, 5, 6
R_PPC_ADDR14, R_PPC_ADDR14_BRTAKEN, R_PPC_ADDR14_BRNTAKEN = 7, 8, 9
R_PPC_REL24, R_PPC_REL14, R_PPC_REL14_BRTAKEN, R_PPC_REL14_BRNTAKEN = 10, 11, 12, 13
R_DOLPHIN_NOP, R_DOLPHIN_SECTION, R_DOLPHIN_END = 201, 202, 203
REACH = 0x2000000  # ±32 MiB de un bl


class RelError(Exception):
    pass


def align(v, a):
    return (v + a - 1) & ~(a - 1)


# ------------------------------------------------------------------ REL --
class Rel:
    def __init__(self, name, data):
        self.name, self.data = name, bytearray(data)
        (self.id, _n, _p, nsec, sec_off, self.name_off, self.name_size, self.version,
         self.bss_size, self.rel_off, self.imp_off, self.imp_size) = struct.unpack_from(">12I", data, 0)
        (self.prolog_sec, self.epilog_sec, self.unres_sec, self.bss_sec) = data[0x30:0x34]
        self.prolog, self.epilog, self.unres = struct.unpack_from(">3I", data, 0x34)
        self.align = struct.unpack_from(">I", data, 0x40)[0] if self.version >= 2 else 32
        self.bss_align = struct.unpack_from(">I", data, 0x44)[0] if self.version >= 2 else 32
        self.header_size = {1: 0x40, 2: 0x48}.get(self.version, 0x4C)
        if self.version not in (1, 2, 3) or nsec == 0 or nsec > 64:
            raise RelError(f"{name}: no parece un REL (versión {self.version}, {nsec} secciones)")
        self.sec_off = sec_off
        self.sections = []  # (offset en archivo, tamaño, ejecutable, bss)
        for i in range(nsec):
            off, size = struct.unpack_from(">II", data, sec_off + i * 8)
            exe = bool(off & 1)
            off &= ~1
            self.sections.append((off, size, exe, off == 0 and size > 0))
        self.addr = [0] * nsec  # dirección fija de cada sección

    def imports(self):
        for i in range(self.imp_size // 8):
            yield struct.unpack_from(">II", self.data, self.imp_off + i * 8)


def load_rels(path):
    """Carpeta con *.rel, o rels.arc (U8, opcionalmente LZ)."""
    out = []
    if os.path.isdir(path):
        for fn in sorted(os.listdir(path)):
            if fn.lower().endswith((".rel", ".rel.lz")):
                with open(os.path.join(path, fn), "rb") as fh:
                    out.append((fn, fh.read()))
    else:
        with open(path, "rb") as fh:
            data = fh.read()
        if lz.is_lz(data):
            data = lz.decompress(data)
        arc = u8.parse(data)
        for f in arc.files:
            if f.path.lower().endswith((".rel", ".rel.lz")):
                out.append((os.path.basename(f.path), arc.get(f)))
    rels = []
    for fn, data in out:
        if fn.lower().endswith(".lz") and lz.is_lz(data):
            data = lz.decompress(data)
        name = re.sub(r"\.rel(\.lz)?$", "", fn, flags=re.I)
        rels.append(Rel(name, data))
    if not rels:
        raise RelError(f"{path}: no hay RELs")
    return rels


# ------------------------------------------------------------------ DOL --
class Dol:
    def __init__(self, data):
        self.data = bytearray(data)
        self.offs = list(struct.unpack_from(">18I", data, 0))
        self.addrs = list(struct.unpack_from(">18I", data, 0x48))
        self.sizes = list(struct.unpack_from(">18I", data, 0x90))
        self.bss_addr, self.bss_size, self.entry = struct.unpack_from(">3I", data, 0xD8)

    def text_range(self):
        segs = [(self.addrs[i], self.addrs[i] + self.sizes[i]) for i in range(7) if self.sizes[i]]
        return min(a for a, _ in segs), max(b for _, b in segs)

    def add_segment(self, is_text, addr, payload):
        slots = range(0, 7) if is_text else range(7, 18)
        free = [i for i in slots if self.sizes[i] == 0]
        if not free:
            raise RelError("el main.dol no tiene huecos de segmento libres")
        i = free[0]
        while len(self.data) % 32:
            self.data.append(0)
        self.offs[i], self.addrs[i], self.sizes[i] = len(self.data), addr, len(payload)
        self.data += payload
        while len(self.data) % 32:
            self.data.append(0)

    def build(self):
        struct.pack_into(">18I", self.data, 0, *self.offs)
        struct.pack_into(">18I", self.data, 0x48, *self.addrs)
        struct.pack_into(">18I", self.data, 0x90, *self.sizes)
        return bytes(self.data)


# --------------------------------------------------------------- layout --
def layout(rels, lo, hi, dol_text):
    """Asigna direcciones. Código primero (tiene que alcanzar el DOL), datos después."""
    pos = lo
    for r in sorted(rels, key=lambda r: r.id):
        for i, (off, size, exe, bss) in enumerate(r.sections):
            if size and exe:
                pos = align(pos, max(32, r.align))
                r.addr[i] = pos
                pos += size
    text_end = pos
    dlo, dhi = dol_text
    if text_end - dlo > REACH or dhi - lo > REACH:
        raise RelError(f"el código de los RELs ({lo:08X}-{text_end:08X}) no queda a ±32 MiB del DOL "
                       f"({dlo:08X}-{dhi:08X}): elige otra --ventana")
    for r in sorted(rels, key=lambda r: r.id):
        for i, (off, size, exe, bss) in enumerate(r.sections):
            if size and not exe and not bss:
                pos = align(pos, max(8, r.align))
                r.addr[i] = pos
                pos += size
    for r in sorted(rels, key=lambda r: r.id):
        for i, (off, size, exe, bss) in enumerate(r.sections):
            if bss:
                pos = align(pos, max(8, r.bss_align))
                r.addr[i] = pos
                pos += size
    for r in sorted(rels, key=lambda r: r.id):
        pos = align(pos, 32)
        r.header_addr = pos
        pos += r.header_size + len(r.sections) * 8
    if pos > hi:
        raise RelError(f"los RELs ocupan {pos - lo:#x} bytes y la ventana {lo:08X}-{hi:08X} solo {hi - lo:#x}")
    return text_end, pos


# ----------------------------------------------------------- relocation --
def apply_relocations(rels, dol_text):
    by_id = {r.id: r for r in rels}
    if len(by_id) != len(rels):
        raise RelError("hay dos RELs con el mismo id")
    images = {}
    for r in rels:
        images[r.id] = [bytearray(r.data[off:off + size]) if size and not bss else None
                        for off, size, exe, bss in r.sections]
    stats = {"reubicaciones": 0, "bl_al_dol": 0, "bl_entre_modulos": 0}
    for r in rels:
        for module, rel_off in r.imports():
            p = rel_off
            sec, cursor = None, 0
            while True:
                delta, typ, tsec, addend = struct.unpack_from(">HBBI", r.data, p)
                p += 8
                cursor += delta
                if typ == R_DOLPHIN_END:
                    break
                if typ == R_DOLPHIN_SECTION:
                    sec, cursor = tsec, 0
                    continue
                if typ in (R_DOLPHIN_NOP, R_PPC_NONE):
                    continue
                if sec is None or images[r.id][sec] is None:
                    raise RelError(f"{r.name}: reubicación sin sección destino")
                if module == 0:
                    target = addend
                else:
                    other = by_id.get(module)
                    if other is None:
                        raise RelError(f"{r.name}: importa del módulo {module}, que no está en rels.arc")
                    target = other.addr[tsec] + addend
                img = images[r.id][sec]
                P = r.addr[sec] + cursor
                o = cursor
                target &= 0xFFFFFFFF
                if typ == R_PPC_ADDR32:
                    struct.pack_into(">I", img, o, target)
                elif typ == R_PPC_ADDR24:
                    w = struct.unpack_from(">I", img, o)[0]
                    struct.pack_into(">I", img, o, (w & ~0x03FFFFFC) | (target & 0x03FFFFFC))
                elif typ in (R_PPC_ADDR16, R_PPC_ADDR16_LO):
                    struct.pack_into(">H", img, o, target & 0xFFFF)
                elif typ == R_PPC_ADDR16_HI:
                    struct.pack_into(">H", img, o, target >> 16)
                elif typ == R_PPC_ADDR16_HA:
                    struct.pack_into(">H", img, o, ((target + 0x8000) >> 16) & 0xFFFF)
                elif typ in (R_PPC_ADDR14, R_PPC_ADDR14_BRTAKEN, R_PPC_ADDR14_BRNTAKEN):
                    w = struct.unpack_from(">I", img, o)[0]
                    struct.pack_into(">I", img, o, (w & ~0xFFFC) | (target & 0xFFFC))
                elif typ == R_PPC_REL24:
                    d = target - P
                    if not -REACH <= d < REACH:
                        raise RelError(f"{r.name}: bl en {P:08X} a {target:08X} fuera de alcance")
                    w = struct.unpack_from(">I", img, o)[0]
                    struct.pack_into(">I", img, o, (w & ~0x03FFFFFC) | (d & 0x03FFFFFC))
                    stats["bl_al_dol" if module == 0 else "bl_entre_modulos"] += module != r.id
                elif typ in (R_PPC_REL14, R_PPC_REL14_BRTAKEN, R_PPC_REL14_BRNTAKEN):
                    d = target - P
                    if not -0x8000 <= d < 0x8000:
                        raise RelError(f"{r.name}: bc en {P:08X} a {target:08X} fuera de alcance")
                    w = struct.unpack_from(">I", img, o)[0]
                    struct.pack_into(">I", img, o, (w & ~0xFFFC) | (d & 0xFFFC))
                else:
                    raise RelError(f"{r.name}: tipo de reubicación {typ} desconocido")
                stats["reubicaciones"] += 1
    return images, stats


def linked_header(r):
    """Encabezado como queda tras OSLink: secciones con dirección absoluta
    (conservando el bit de ejecutable) y prolog/epilog/unresolved absolutos."""
    h = bytearray(r.data[:r.header_size])
    struct.pack_into(">III", h, 4, 0, 0, len(r.sections))
    struct.pack_into(">I", h, 0x10, r.header_addr + r.header_size)
    struct.pack_into(">III", h, 0x24, 0, 0, 0)  # rel/imp ya aplicados en la PC

    def absaddr(sec, off):
        return r.addr[sec] + off if sec else 0

    struct.pack_into(">III", h, 0x34, absaddr(r.prolog_sec, r.prolog), absaddr(r.epilog_sec, r.epilog),
                     absaddr(r.unres_sec, r.unres))
    table = bytearray()
    for i, (off, size, exe, bss) in enumerate(r.sections):
        table += struct.pack(">II", (r.addr[i] | int(exe)) if size else 0, size)
    return bytes(h + table)


# ------------------------------------------------------------------ MAP --
SYM = re.compile(r'^(\S+) = (\.\w+):0x([0-9A-Fa-f]+); // type:function')


def rel_map(r, cfg_rel):
    """Funciones del REL con su dirección fija, de los símbolos del decomp."""
    sp, sy = os.path.join(cfg_rel, "splits.txt"), os.path.join(cfg_rel, "symbols.txt")
    if not (os.path.isfile(sp) and os.path.isfile(sy)):
        return None
    names = []
    for line in _lines(sp):
        m = re.match(r'\s+(\.\w+)\s+type:', line)
        if m:
            names.append(m[1])
        elif names and line.strip() and not line[0].isspace():
            break
    real = [i for i, (off, size, exe, bss) in enumerate(r.sections) if size]
    if len(real) != len(names):
        return None
    secmap = dict(zip(names, real))
    out = []
    for line in _lines(sy):
        m = SYM.match(line)
        if m and m[2] in secmap:
            out.append((r.addr[secmap[m[2]]] + int(m[3], 16), m[1]))
    return out


# ----------------------------------------------------------------- main --
def prelink(dol_bytes, rels, lo, hi, ss_config=None):
    dol = Dol(dol_bytes)
    dol_text = dol.text_range()
    text_end, end = layout(rels, lo, hi, dol_text)
    images, stats = apply_relocations(rels, dol_text)
    text = bytearray(text_end - lo)
    data = bytearray(end - text_end)
    slots = {"ventana": [f"{lo:08X}", f"{hi:08X}"], "codigo_hasta": f"{text_end:08X}",
             "datos_hasta": f"{end:08X}", "modulos": []}
    maps, sin_map = [], []
    for r in sorted(rels, key=lambda r: r.id):
        secs = []
        for i, (off, size, exe, bss) in enumerate(r.sections):
            if not size:
                continue
            a = r.addr[i]
            if images[r.id][i] is not None:
                buf, base = (text, lo) if exe else (data, text_end)
                buf[a - base:a - base + size] = images[r.id][i]
            secs.append({"indice": i, "dir": f"{a:08X}", "tam": size,
                         "tipo": "bss" if bss else ("codigo" if exe else "datos")})
        hdr = linked_header(r)
        data[r.header_addr - text_end:r.header_addr - text_end + len(hdr)] = hdr
        slots["modulos"].append({
            "nombre": r.name, "id": r.id, "encabezado": f"{r.header_addr:08X}", "secciones": secs,
            "bss": [s for s in secs if s["tipo"] == "bss"],
            "prolog": f"{struct.unpack_from('>I', hdr, 0x34)[0]:08X}",
            "epilog": f"{struct.unpack_from('>I', hdr, 0x38)[0]:08X}",
            "unresolved": f"{struct.unpack_from('>I', hdr, 0x3C)[0]:08X}"})
        if ss_config:
            m = rel_map(r, os.path.join(ss_config, "rels", r.name))
            if m is None:
                sin_map.append(r.name)
            else:
                maps += m
    dol.add_segment(True, lo, bytes(text))
    dol.add_segment(False, text_end, bytes(data))
    slots["estadisticas"] = stats
    slots["sin_map"] = sin_map
    return dol.build(), slots, sorted(maps)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dol", required=True)
    ap.add_argument("--rels", required=True, help="rels.arc o carpeta con los .rel")
    ap.add_argument("-o", "--salida", required=True)
    ap.add_argument("--ss-config", help="<zeldaret/ss>/config/SOUE01 (para MAP_rels.txt)")
    ap.add_argument("--ventana", default="0x81800000:0x82400000")
    a = ap.parse_args()
    lo, hi = (int(x, 0) for x in a.ventana.split(":"))
    with open(a.dol, "rb") as fh:
        dol_bytes = fh.read()
    try:
        rels = load_rels(a.rels)
        out_dol, slots, maps = prelink(dol_bytes, rels, lo, hi, a.ss_config)
    except RelError as e:
        sys.exit(f"rel_prelink: {e}")
    os.makedirs(a.salida, exist_ok=True)
    with open(os.path.join(a.salida, "main_rels.dol"), "wb") as fh:
        fh.write(out_dol)
    with open(os.path.join(a.salida, "rel_slots.json"), "w", encoding="utf-8") as fh:
        json.dump(slots, fh, indent=1, ensure_ascii=False)
    if a.ss_config:
        with open(os.path.join(a.salida, "MAP_rels.txt"), "w", encoding="utf-8") as fh:
            fh.write(f"# RELs de SOUE01 pre-enlazados en {lo:08X}: {len(maps)} funciones (zeldaret/ss, CC0)\n")
            for addr, name in maps:
                fh.write(f"{addr:08x} {name}\n")
    st = slots["estadisticas"]
    print(f"{len(rels)} RELs: código {slots['ventana'][0]}-{slots['codigo_hasta']}, "
          f"datos hasta {slots['datos_hasta']}; {st['reubicaciones']} reubicaciones, "
          f"{st['bl_al_dol']} bl al DOL, {st['bl_entre_modulos']} entre módulos")
    if slots["sin_map"]:
        print(f"aviso: {len(slots['sin_map'])} RELs sin MAP (secciones distintas del decomp): "
              + ", ".join(slots["sin_map"][:8]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
