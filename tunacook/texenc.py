"""Codifica texturas a formatos nativos de la Mali-G31 (GLES 3.x).

Política "papilla": la consola nunca decodifica GX en CPU. Cada textura sale
de la PC ya en formato de GPU, con su cadena de mipmaps lista:

  origen GX          con astcenc            sin astcenc (fallback)
  I4/I8              R8 (exacto)            R8
  IA4/IA8            RG8 (exacto)           RG8
  CMPR opaco         ASTC 6x6 (3.56 bpp)    ETC1/ETC2-RGB (4 bpp)
  CMPR con alfa 1b   ASTC 6x6               RGB5A1
  RGB565             ASTC 4x4               RGB565
  RGB5A3/RGBA8/Cx    ASTC 4x4 (8 bpp)       RGBA4444 (o RGBA8 en calidad alta)

ASTC 6x6 ocupa menos que el CMPR original, así que no hace falta reducir
resolución: misma nitidez que en la Wii, cero decodificación en la consola.
"""
import os
import shutil
import struct
import subprocess
import tempfile

import numpy as np
from PIL import Image

from . import gxtex

# Formatos de salida (deben coincidir con runtime/include/tuna/tuna_tex.h)
F_RGBA8, F_RGB565, F_RGBA4444, F_RGB5A1 = 0, 1, 2, 3
F_ASTC4, F_ASTC6, F_ETC2RGB, F_RG8, F_R8, F_ASTC8 = 4, 5, 6, 8, 9, 10
FMT_NAME = {0: "RGBA8", 1: "RGB565", 2: "RGBA4444", 3: "RGB5A1", 4: "ASTC4x4",
            5: "ASTC6x6", 6: "ETC2_RGB", 8: "RG8", 9: "R8", 10: "ASTC8x8"}
ASTC_BLOCK = {F_ASTC4: "4x4", F_ASTC6: "6x6", F_ASTC8: "8x8"}

FLAG_ALPHA = 1
FLAG_INTENSITY = 2  # el runtime aplica swizzle (R->RGBA o RG->III A)

ASTCENC = (shutil.which("astcenc") or shutil.which("astcenc-avx2")
           or shutil.which("astcenc-sse4.1") or shutil.which("astcenc-neon"))


def mip_chain(img: np.ndarray, levels: int):
    out = [img]
    im = Image.fromarray(img, "RGBA")
    w, h = im.size
    for _ in range(levels - 1):
        if w == 1 and h == 1:
            break
        w, h = max(1, w // 2), max(1, h // 2)
        im = im.resize((w, h), Image.BOX)
        out.append(np.asarray(im))
    return out


# ---------------------------------------------------------------- ETC1 ----
ETC_TABLES = np.array([[2, 8], [5, 17], [9, 29], [13, 42], [18, 60],
                       [24, 80], [33, 106], [47, 183]], np.int32)
# índice de pixel -> modificador: 0:+a 1:+b 2:-a 3:-b
_MODS = np.stack([ETC_TABLES[:, 0], ETC_TABLES[:, 1],
                  -ETC_TABLES[:, 0], -ETC_TABLES[:, 1]], 1)  # (8,4)
_W = np.array([3, 6, 1], np.int32)  # peso perceptual aproximado R,G,B


def _etc1_blocks(img):
    h, w = img.shape[:2]
    ph, pw = (h + 3) // 4 * 4, (w + 3) // 4 * 4
    pad = np.zeros((ph, pw, 3), np.uint8)
    pad[:h, :w] = img[..., :3]
    pad[h:, :w] = pad[h - 1:h, :w]
    pad[:, w:] = pad[:, w - 1:w]
    blk = pad.reshape(ph // 4, 4, pw // 4, 4, 3).transpose(0, 2, 3, 1, 4)  # by,bx,x,y,c
    return blk.reshape(-1, 16, 3).astype(np.int32), ph // 4, pw // 4  # pixel i = x*4+y


def _subblock_best(px, base):
    """px (N,8,3), base (N,3) -> err (N,), tabla (N,), idx (N,8)."""
    cand = np.clip(base[:, None, None, :] + _MODS[None, :, :, None], 0, 255)  # N,8,4,3
    d = cand[:, :, :, None, :] - px[:, None, None, :, :]  # N,8,4,8,3
    e = (d * d * _W).sum(-1)  # N,8,4,8
    best_mod = e.argmin(2)  # N,8(tabla),8(px)
    best_e = e.min(2).sum(-1)  # N,8
    t = best_e.argmin(1)
    n = np.arange(px.shape[0])
    return best_e[n, t], t, best_mod[n, t]


def encode_etc1(img: np.ndarray) -> bytes:
    """ETC1 (= subconjunto válido de ETC2 RGB8). Procesa en franjas de 64 px."""
    if img.shape[0] > 64:
        return b"".join(_encode_etc1(img[y:y + 64]) for y in range(0, img.shape[0], 64))
    return _encode_etc1(img)


def _encode_etc1(img: np.ndarray) -> bytes:
    blk, nby, nbx = _etc1_blocks(img)
    N = blk.shape[0]
    xs = np.arange(16) // 4
    ys = np.arange(16) % 4
    best = None
    for flip in (0, 1):
        sel = (ys < 2) if flip else (xs < 2)
        i1, i2 = np.where(sel)[0], np.where(~sel)[0]
        p1, p2 = blk[:, i1], blk[:, i2]
        a1, a2 = p1.mean(1), p2.mean(1)
        q1 = np.clip(np.round(a1 * 31 / 255), 0, 31).astype(np.int32)
        q2 = np.clip(np.round(a2 * 31 / 255), 0, 31).astype(np.int32)
        dq = q2 - q1
        diff = np.all((dq >= -4) & (dq <= 3), 1)
        r1 = np.clip(np.round(a1 * 15 / 255), 0, 15).astype(np.int32)
        r2 = np.clip(np.round(a2 * 15 / 255), 0, 15).astype(np.int32)
        b1 = np.where(diff[:, None], (q1 << 3) | (q1 >> 2), r1 * 17)
        b2 = np.where(diff[:, None], (q2 << 3) | (q2 >> 2), r2 * 17)
        e1, t1, m1 = _subblock_best(p1, b1)
        e2, t2, m2 = _subblock_best(p2, b2)
        err = e1 + e2
        cand = dict(err=err, flip=flip, diff=diff, q1=q1, dq=dq, r1=r1, r2=r2,
                    t1=t1, t2=t2, m1=m1, m2=m2, i1=i1, i2=i2)
        if best is None:
            best = [cand, cand]
        else:
            best[1] = cand
    c0, c1 = best
    use1 = c1["err"] < c0["err"]

    def pick(k):
        a, b = c0[k], c1[k]
        if isinstance(a, int):
            return np.where(use1, b, a)
        m = use1.reshape((-1,) + (1,) * (a.ndim - 1))
        return np.where(m, b, a)

    diff = pick("diff")
    flip = np.where(use1, 1, 0)
    q1, dq, r1, r2 = pick("q1"), pick("dq"), pick("r1"), pick("r2")
    t1, t2 = pick("t1"), pick("t2")
    # índices de pixel por posición (0..15)
    idx = np.zeros((N, 16), np.int64)
    for c, u in ((c0, ~use1), (c1, use1)):
        rows = np.where(u)[0]
        idx[rows[:, None], c["i1"][None, :]] = c["m1"][rows]
        idx[rows[:, None], c["i2"][None, :]] = c["m2"][rows]
    msb = (idx >> 1) & 1
    lsb = idx & 1
    bitpos = np.arange(16, dtype=np.uint64)
    lo = ((msb.astype(np.uint64) << (bitpos + 16)).sum(1)
          | (lsb.astype(np.uint64) << bitpos).sum(1))
    dqm = (dq & 7).astype(np.uint64)
    hi_diff = ((q1[:, 0].astype(np.uint64) << 27) | (dqm[:, 0] << 24)
               | (q1[:, 1].astype(np.uint64) << 19) | (dqm[:, 1] << 16)
               | (q1[:, 2].astype(np.uint64) << 11) | (dqm[:, 2] << 8))
    hi_ind = ((r1[:, 0].astype(np.uint64) << 28) | (r2[:, 0].astype(np.uint64) << 24)
              | (r1[:, 1].astype(np.uint64) << 20) | (r2[:, 1].astype(np.uint64) << 16)
              | (r1[:, 2].astype(np.uint64) << 12) | (r2[:, 2].astype(np.uint64) << 8))
    hi = np.where(diff, hi_diff, hi_ind)
    hi |= (t1.astype(np.uint64) << 5) | (t2.astype(np.uint64) << 2)
    hi |= diff.astype(np.uint64) << 1 | flip.astype(np.uint64)
    words = (hi << 32) | lo
    return words.astype(">u8").tobytes()  # orden de bloques: filas de bloques


def decode_etc1(data: bytes, w: int, h: int) -> np.ndarray:
    """Decodificador de referencia (para pruebas)."""
    nbx, nby = (w + 3) // 4, (h + 3) // 4
    words = np.frombuffer(data, ">u8")[:nbx * nby]
    out = np.zeros((nby * 4, nbx * 4, 3), np.uint8)
    for bi, wd in enumerate(words.tolist()):
        hi, lo = wd >> 32, wd & 0xFFFFFFFF
        diff, flip = (hi >> 1) & 1, hi & 1
        t1, t2 = (hi >> 5) & 7, (hi >> 2) & 7
        if diff:
            c1 = [(hi >> s) & 31 for s in (27, 19, 11)]
            d = [((hi >> s) & 7) for s in (24, 16, 8)]
            d = [x - 8 if x >= 4 else x for x in d]
            c2 = [c1[i] + d[i] for i in range(3)]
            b1 = [(c << 3) | (c >> 2) for c in c1]
            b2 = [(c << 3) | (c >> 2) for c in c2]
        else:
            b1 = [((hi >> s) & 15) * 17 for s in (28, 20, 12)]
            b2 = [((hi >> s) & 15) * 17 for s in (24, 16, 8)]
        by, bx = divmod(bi, nbx)
        for i in range(16):
            x, y = i // 4, i % 4
            second = (y >= 2) if flip else (x >= 2)
            base, t = (b2, t2) if second else (b1, t1)
            m = (((lo >> (i + 16)) & 1) << 1) | ((lo >> i) & 1)
            mod = int(_MODS[t][m])
            out[by * 4 + y, bx * 4 + x] = [min(255, max(0, c + mod)) for c in base]
    return out[:h, :w]


# --------------------------------------------------------- 16/8-bit raw ---
def pack_raw(img, f):
    r, g, b, a = [img[..., i].astype(np.uint16) for i in range(4)]
    if f == F_RGBA8:
        return img.astype(np.uint8).tobytes()
    if f == F_RGB565:
        v = (r >> 3) << 11 | (g >> 2) << 5 | (b >> 3)
    elif f == F_RGBA4444:
        v = (r >> 4) << 12 | (g >> 4) << 8 | (b >> 4) << 4 | (a >> 4)
    elif f == F_RGB5A1:
        v = (r >> 3) << 11 | (g >> 3) << 6 | (b >> 3) << 1 | (a >= 128)
    elif f == F_RG8:
        return np.stack([img[..., 0], img[..., 3]], -1).astype(np.uint8).tobytes()
    elif f == F_R8:
        return img[..., 0].astype(np.uint8).tobytes()
    else:
        raise ValueError(f)
    return v.astype("<u2").tobytes()


def encode_astc(img, f, quality="medium"):
    with tempfile.TemporaryDirectory() as td:
        src, dst = os.path.join(td, "i.png"), os.path.join(td, "o.astc")
        Image.fromarray(img, "RGBA").save(src)
        subprocess.run([ASTCENC, "-cl", src, dst, ASTC_BLOCK[f], f"-{quality}",
                        "-silent"], check=True)
        with open(dst, "rb") as fh:
            return fh.read()[16:]  # quitar cabecera .astc


# --------------------------------------------------------------- policy ---
def choose_format(gx_fmt, img, profile):
    a = img[..., 3]
    has_alpha = bool((a < 255).any())
    binary_alpha = has_alpha and bool(np.isin(a, (0, 255)).all())
    use_astc = ASTCENC is not None and profile.get("astc", True)
    small = img.shape[0] * img.shape[1] <= profile.get("raw_below_px", 256)
    if gx_fmt in (gxtex.I4, gxtex.I8):
        return F_R8, FLAG_INTENSITY
    if gx_fmt in (gxtex.IA4, gxtex.IA8):
        return F_RG8, FLAG_INTENSITY | FLAG_ALPHA
    flag = FLAG_ALPHA if has_alpha else 0
    if small:
        return (F_RGBA8 if has_alpha else F_RGB565), flag
    if gx_fmt == gxtex.CMPR:
        if use_astc:
            return F_ASTC6, flag
        return (F_RGB5A1 if has_alpha else F_ETC2RGB), flag
    if use_astc:
        return F_ASTC4, flag
    if not has_alpha:
        return F_RGB565 if gx_fmt == gxtex.RGB565 else F_ETC2RGB, 0
    if binary_alpha:
        return F_RGB5A1, flag
    hq = profile.get("quality", "balanced") == "high" and gx_fmt == gxtex.RGBA8
    return (F_RGBA8 if hq else F_RGBA4444), flag


def encode_level(img, f, profile):
    if f in ASTC_BLOCK:
        return encode_astc(img, f, profile.get("astc_quality", "medium"))
    if f == F_ETC2RGB:
        return encode_etc1(img)
    return pack_raw(img, f)


def build_ttx(gx_fmt, img, levels, profile):
    """Devuelve el blob TTX1 listo para el .pak."""
    max_side = profile.get("max_texture", 1024)
    while max(img.shape[:2]) > max_side and levels > 1:
        img = mip_chain(img, 2)[1]
        levels -= 1
    f, flags = choose_format(gx_fmt, img, profile)
    chain = mip_chain(img, levels)
    blobs = [encode_level(lv, f, profile) for lv in chain]
    h, w = img.shape[:2]
    head = struct.pack("<4sHHHHI", b"TTX1", w, h, len(blobs), f, flags)
    table_size = len(blobs) * 8
    off = len(head) + table_size
    table, data = b"", b""
    for b in blobs:
        table += struct.pack("<II", off + len(data), len(b))
        data += b
        data += bytes((-len(data)) % 4)
    return head + table + data, f
