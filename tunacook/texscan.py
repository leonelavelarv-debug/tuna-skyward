"""Localiza texturas GX dentro de archivos del juego: BTI, BMD/BDL (TEX1) y TPL.

Cada TexRef indica dónde están los bytes de la textura dentro del archivo,
para poder (1) cocinarla a formato GPU de la Mali y (2) sustituirla en el
archivo por un "stub" con su clave, del mismo tamaño.
"""
import struct
from dataclasses import dataclass
from typing import Optional

from . import gxtex


@dataclass
class TexRef:
    data_off: int
    fmt: int
    w: int
    h: int
    levels: int
    tlut_off: Optional[int] = None
    tlut_fmt: int = 0
    tlut_count: int = 0
    origin: str = ""

    @property
    def base_size(self):
        return gxtex.level_size(self.fmt, self.w, self.h)

    @property
    def full_size(self):
        return gxtex.total_size(self.fmt, self.w, self.h, self.levels)


def _bti_header(buf, hoff, origin):
    fmt = buf[hoff]
    w, h = struct.unpack_from(">HH", buf, hoff + 2)
    tlut_fmt = buf[hoff + 0x09]
    tlut_count = struct.unpack_from(">H", buf, hoff + 0x0A)[0]
    tlut_rel = struct.unpack_from(">I", buf, hoff + 0x0C)[0]
    mips = buf[hoff + 0x18]
    data_rel = struct.unpack_from(">I", buf, hoff + 0x1C)[0]
    if fmt not in gxtex.BLOCK or w == 0 or h == 0 or w > 1024 or h > 1024:
        return None
    ref = TexRef(hoff + data_rel, fmt, w, h, max(1, mips), origin=origin)
    if fmt in gxtex.PALETTED and tlut_count:
        ref.tlut_off, ref.tlut_fmt, ref.tlut_count = hoff + tlut_rel, tlut_fmt, tlut_count
    if ref.data_off + ref.base_size > len(buf):
        return None
    return ref


def scan_bti(buf, origin=""):
    r = _bti_header(buf, 0, origin)
    return [r] if r else []


def scan_j3d(buf, origin=""):
    """BMD/BDL: recorre secciones hasta TEX1."""
    if len(buf) < 0x20 or buf[:4] != b"J3D2":
        return []
    count = struct.unpack_from(">I", buf, 0x0C)[0]
    off, refs = 0x20, []
    for _ in range(count):
        if off + 8 > len(buf):
            break
        tag, size = buf[off:off + 4], struct.unpack_from(">I", buf, off + 4)[0]
        if tag == b"TEX1":
            n = struct.unpack_from(">H", buf, off + 8)[0]
            hdrs = off + struct.unpack_from(">I", buf, off + 0x0C)[0]
            seen = set()
            for i in range(n):
                r = _bti_header(buf, hdrs + i * 0x20, f"{origin}#tex{i}")
                if r and r.data_off not in seen:  # TEX1 comparte datos entre headers
                    seen.add(r.data_off)
                    refs.append(r)
        if size == 0:
            break
        off += size
    return refs


def scan_tpl(buf, origin=""):
    if len(buf) < 12 or struct.unpack_from(">I", buf, 0)[0] != 0x0020AF30:
        return []
    n, table = struct.unpack_from(">II", buf, 4)
    refs = []
    for i in range(n):
        img_h, pal_h = struct.unpack_from(">II", buf, table + i * 8)
        h, w, fmt, data = struct.unpack_from(">HHII", buf, img_h)
        minlod, maxlod = buf[img_h + 0x21], buf[img_h + 0x22]
        if fmt not in gxtex.BLOCK:
            continue
        r = TexRef(data, fmt, w, h, max(1, maxlod - minlod + 1), origin=f"{origin}#tpl{i}")
        if pal_h and fmt in gxtex.PALETTED:
            cnt, _unp, _pad, pfmt, pdata = struct.unpack_from(">HBBII", buf, pal_h)
            r.tlut_off, r.tlut_fmt, r.tlut_count = pdata, pfmt, cnt
        refs.append(r)
    return refs


def _brres_subfiles(buf):
    """-> [(offset, magic)] de cada subarchivo de un BRRES (nw4r::g3d)."""
    if len(buf) < 0x10 or buf[:4] != b"bres" or buf[4:6] != b"\xfe\xff":
        return []
    root = struct.unpack_from(">H", buf, 0x0C)[0]
    if buf[root:root + 4] != b"root":
        return []

    def group(goff):
        if goff + 8 > len(buf):
            return []
        n = struct.unpack_from(">I", buf, goff + 4)[0]
        out = []
        for i in range(1, n + 1):  # la entrada 0 es la raíz del árbol de búsqueda
            e = goff + 8 + i * 16
            if e + 16 > len(buf):
                break
            data = struct.unpack_from(">i", buf, e + 12)[0]
            if data:
                out.append(goff + data)
        return out

    subs = []
    for folder in group(root + 8):
        for sub in group(folder):
            if 0 <= sub < len(buf) - 4:
                subs.append((sub, bytes(buf[sub:sub + 4])))
    return subs


def _cstr(buf, off):
    if not 0 <= off < len(buf):
        return ""
    end = buf.find(b"\0", off)
    return bytes(buf[off:end if end >= 0 else len(buf)]).decode("ascii", "replace")


def scan_brres(buf, origin=""):
    """BRRES: TEX0 (con su PLT0 del mismo nombre si es de paleta)."""
    subs = _brres_subfiles(buf)
    palettes = {}
    for off, magic in subs:
        if magic == b"PLT0" and off + 0x20 <= len(buf):
            data, name = struct.unpack_from(">ii", buf, off + 0x10)
            pfmt, cnt = struct.unpack_from(">IH", buf, off + 0x18)
            palettes[_cstr(buf, off + name)] = (off + data, pfmt, cnt)
    refs, seen = [], set()
    for off, magic in subs:
        if magic != b"TEX0" or off + 0x30 > len(buf):
            continue
        data, name, flags = struct.unpack_from(">iiI", buf, off + 0x10)
        w, h, fmt, levels = struct.unpack_from(">HHII", buf, off + 0x1C)
        tname = _cstr(buf, off + name)
        if fmt not in gxtex.BLOCK or w == 0 or h == 0 or w > 1024 or h > 1024:
            continue
        r = TexRef(off + data, fmt, w, h, max(1, levels), origin=f"{origin}#{tname}")
        if fmt in gxtex.PALETTED:
            pal = palettes.get(tname)
            if not pal:  # sin paleta no se puede cocinar: se queda como está
                continue
            r.tlut_off, r.tlut_fmt, r.tlut_count = pal
        if r.data_off + r.base_size > len(buf) or r.data_off in seen:
            continue
        seen.add(r.data_off)
        refs.append(r)
    return refs


def scan(name: str, buf: bytes):
    n = name.lower()
    if n.endswith((".brres", ".brtex", ".brmdl")) or bytes(buf[:4]) == b"bres":
        return scan_brres(buf, name)
    if n.endswith(".bti"):
        return scan_bti(buf, name)
    if n.endswith((".bmd", ".bdl")):
        return scan_j3d(buf, name)
    if n.endswith(".tpl"):
        return scan_tpl(buf, name)
    return []
