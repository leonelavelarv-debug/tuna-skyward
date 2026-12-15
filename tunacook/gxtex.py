"""Decodificador de texturas GX (GameCube/Wii) a RGBA8 con numpy.

Formatos: I4 I8 IA4 IA8 RGB565 RGB5A3 RGBA8 C4 C8 C14X2 CMPR.
Los datos GX vienen en bloques (tiles) y big-endian.
"""
import numpy as np

I4, I8, IA4, IA8, RGB565, RGB5A3, RGBA8, C4, C8, C14X2, CMPR = 0, 1, 2, 3, 4, 5, 6, 8, 9, 0xA, 0xE
TLUT_IA8, TLUT_RGB565, TLUT_RGB5A3 = 0, 1, 2

# formato -> (ancho de bloque, alto de bloque, bits por pixel)
BLOCK = {
    I4: (8, 8, 4), I8: (8, 4, 8), IA4: (8, 4, 8), IA8: (4, 4, 16),
    RGB565: (4, 4, 16), RGB5A3: (4, 4, 16), RGBA8: (4, 4, 32),
    C4: (8, 8, 4), C8: (8, 4, 8), C14X2: (4, 4, 16), CMPR: (8, 8, 4),
}
NAMES = {I4: "I4", I8: "I8", IA4: "IA4", IA8: "IA8", RGB565: "RGB565",
         RGB5A3: "RGB5A3", RGBA8: "RGBA8", C4: "C4", C8: "C8",
         C14X2: "C14X2", CMPR: "CMPR"}
INTENSITY = {I4, I8, IA4, IA8}
PALETTED = {C4, C8, C14X2}


def level_size(fmt: int, w: int, h: int) -> int:
    bw, bh, bpp = BLOCK[fmt]
    pw = (w + bw - 1) // bw * bw
    ph = (h + bh - 1) // bh * bh
    return pw * ph * bpp // 8


def total_size(fmt, w, h, levels):
    s = 0
    for _ in range(max(1, levels)):
        s += level_size(fmt, w, h)
        w, h = max(1, w // 2), max(1, h // 2)
    return s


def _untile(blocks, w, h, bw, bh):
    """blocks: array (nby, nbx, bh, bw, C) -> imagen (h, w, C)."""
    nby, nbx = blocks.shape[:2]
    img = blocks.transpose(0, 2, 1, 3, 4).reshape(nby * bh, nbx * bw, -1)
    return img[:h, :w]


def _x5(v): return ((v << 3) | (v >> 2)).astype(np.uint8)
def _x6(v): return ((v << 2) | (v >> 4)).astype(np.uint8)
def _x4(v): return (v * 17).astype(np.uint8)
def _x3(v): return ((v << 5) | (v << 2) | (v >> 1)).astype(np.uint8)


def _rgb565(v):
    v = v.astype(np.uint32)
    return np.stack([_x5((v >> 11) & 31), _x6((v >> 5) & 63), _x5(v & 31),
                     np.full(v.shape, 255, np.uint8)], -1)


def _rgb5a3(v):
    v = v.astype(np.uint32)
    opaque = (v & 0x8000) != 0
    r = np.where(opaque, _x5((v >> 10) & 31), _x4((v >> 8) & 15))
    g = np.where(opaque, _x5((v >> 5) & 31), _x4((v >> 4) & 15))
    b = np.where(opaque, _x5(v & 31), _x4(v & 15))
    a = np.where(opaque, 255, _x3((v >> 12) & 7))
    return np.stack([r, g, b, a], -1).astype(np.uint8)


def _ia8(v):
    v = v.astype(np.uint32)
    i = (v & 0xFF).astype(np.uint8)
    a = (v >> 8).astype(np.uint8)
    return np.stack([i, i, i, a], -1)


def decode_tlut(data: bytes, tlut_fmt: int, count: int):
    v = np.frombuffer(data[:count * 2], ">u2")
    return {TLUT_IA8: _ia8, TLUT_RGB565: _rgb565, TLUT_RGB5A3: _rgb5a3}[tlut_fmt](v)


def decode(data: bytes, fmt: int, w: int, h: int, tlut=None, *, gx_transparent=False) -> np.ndarray:
    """Devuelve (h, w, 4) uint8 RGBA."""
    bw, bh, bpp = BLOCK[fmt]
    nbx, nby = (w + bw - 1) // bw, (h + bh - 1) // bh
    nbytes = nbx * nby * bw * bh * bpp // 8
    raw = np.frombuffer(data[:nbytes], np.uint8)
    if raw.size < nbytes:
        raise ValueError("datos de textura incompletos")

    if fmt in (I4, C4):
        n = np.empty(raw.size * 2, np.uint8)
        n[0::2], n[1::2] = raw >> 4, raw & 15
        idx = n.reshape(nby, nbx, bh, bw, 1)
        if fmt == I4:
            i = _x4(idx)
            px = np.concatenate([i, i, i, i], -1)
        else:
            px = tlut[np.minimum(idx[..., 0], len(tlut) - 1)]
    elif fmt in (I8, C8):
        idx = raw.reshape(nby, nbx, bh, bw, 1)
        if fmt == I8:
            px = np.concatenate([idx] * 4, -1)
        else:
            px = tlut[np.minimum(idx[..., 0], len(tlut) - 1)]
    elif fmt == IA4:
        r = raw.reshape(nby, nbx, bh, bw)
        i, a = _x4(r & 15), _x4(r >> 4)
        px = np.stack([i, i, i, a], -1)
    elif fmt in (IA8, RGB565, RGB5A3, C14X2):
        v = np.frombuffer(data[:nbytes], ">u2").reshape(nby, nbx, bh, bw)
        if fmt == IA8:
            px = _ia8(v)
        elif fmt == RGB565:
            px = _rgb565(v)
        elif fmt == RGB5A3:
            px = _rgb5a3(v)
        else:
            px = tlut[np.minimum(v & 0x3FFF, len(tlut) - 1)]
    elif fmt == RGBA8:
        b = raw.reshape(nby, nbx, 2, 16, 2)  # [AR x16][GB x16]
        a, r = b[:, :, 0, :, 0], b[:, :, 0, :, 1]
        g, bl = b[:, :, 1, :, 0], b[:, :, 1, :, 1]
        px = np.stack([r, g, bl, a], -1).reshape(nby, nbx, 4, 4, 4)
    elif fmt == CMPR:
        px = _cmpr(raw, nbx, nby, gx_transparent)
    else:
        raise ValueError(f"formato GX no soportado: {fmt}")
    return np.ascontiguousarray(_untile(px, w, h, bw, bh))


def _cmpr(raw, nbx, nby, gx_transparent=False):
    # macrobloque 8x8 = 4 sub-bloques DXT1 de 8 bytes (TL, TR, BL, BR)
    sb = raw.reshape(nby, nbx, 2, 2, 8)
    c0 = sb[..., 0].astype(np.uint32) << 8 | sb[..., 1]
    c1 = sb[..., 2].astype(np.uint32) << 8 | sb[..., 3]
    p0, p1 = _rgb565(c0).astype(np.int32), _rgb565(c1).astype(np.int32)
    four = (c0 > c1)[..., None]
    p2 = np.where(four, (2 * p0 + p1) // 3, (p0 + p1) // 2)
    # Tuna GX conserva el color medio bajo el alfa cero para el filtrado.
    p3 = np.where(four, (p0 + 2 * p1) // 3, p2 if gx_transparent else 0)
    p2[..., 3] = 255
    p3[..., 3] = np.where(four[..., 0], 255, 0)
    pal = np.stack([p0, p1, p2, p3], -2).astype(np.uint8)  # (...,4,4)
    rows = sb[..., 4:8]  # 4 filas, 2 bits por pixel, MSB primero
    shifts = np.array([6, 4, 2, 0], np.uint8)
    idx = ((rows[..., :, None] >> shifts) & 3).reshape(-1, 16).astype(np.intp)
    pal = pal.reshape(-1, 4, 4)
    out = pal[np.arange(pal.shape[0])[:, None], idx]  # (N,16,4)
    # (nby,nbx,sy,sx,y,x,4) -> (nby,nbx,sy,y,sx,x,4) -> (nby,nbx,8,8,4)
    out = out.reshape(nby, nbx, 2, 2, 4, 4, 4).transpose(0, 1, 2, 4, 3, 5, 6)
    return out.reshape(nby, nbx, 8, 8, 4)


def encode_rgb5a3(img: np.ndarray) -> bytes:
    """Codificador mínimo (para pruebas sintéticas)."""
    h, w, _ = img.shape
    bw, bh = 4, 4
    ph, pw = (h + 3) // 4 * 4, (w + 3) // 4 * 4
    pad = np.zeros((ph, pw, 4), np.uint8)
    pad[:h, :w] = img
    r, g, b, a = [pad[..., i].astype(np.uint16) for i in range(4)]
    opaque = a >= 224
    v_op = 0x8000 | (r >> 3) << 10 | (g >> 3) << 5 | (b >> 3)
    v_tr = (a >> 5) << 12 | (r >> 4) << 8 | (g >> 4) << 4 | (b >> 4)
    v = np.where(opaque, v_op, v_tr).astype(">u2")
    tiles = v.reshape(ph // bh, bh, pw // bw, bw).transpose(0, 2, 1, 3)
    return tiles.tobytes()
