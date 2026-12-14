"""LZ de Nintendo (CX / EGG::StreamDecompLZ): tipos 0x10 (LZ10) y 0x11 (LZ11).

Skyward Sword guarda sus escenarios como `*.arc.LZ` (ver `m_dvd.cpp` del
decomp: `TUncompressInfo_c<EGG::StreamDecompLZ>(5, ".LZ")`). El juego espera
LZ válido, así que el cocinador:

1. descomprime en la PC,
2. cocina las texturas del U8 de dentro,
3. lo vuelve a guardar como LZ10 *solo literales* (`compress_store`): un byte
   de banderas 0x00 cada 8 bytes. El descompresor nativo de Tuna
   (sustituye a CXUncompressLZ y StreamDecompLZ) copia 8 bytes de golpe cuando
   ve 0x00, casi como un memcpy; el `.pak` lo comprime con deflate igual.
"""
import struct


def is_lz(data: bytes) -> bool:
    if len(data) < 4 or data[0] not in (0x10, 0x11):
        return False
    size = data[1] | data[2] << 8 | data[3] << 16
    if size == 0:
        if len(data) < 8:
            return False
        size = struct.unpack_from("<I", data, 4)[0]
    # un tamaño absurdo delata que no es LZ (p. ej. un archivo que empieza por 0x10):
    # LZ nunca crece más de 9/8 (un byte de banderas cada 8 literales)
    return 0 < size <= 256 * 1024 * 1024 and size + 16 >= len(data) * 8 // 9


def header(data: bytes):
    size = data[1] | data[2] << 8 | data[3] << 16
    off = 4
    if size == 0:
        size = struct.unpack_from("<I", data, 4)[0]
        off = 8
    return data[0], size, off


def decompress(src: bytes) -> bytes:
    if not is_lz(src):
        raise ValueError("no es LZ10/LZ11")
    kind, size, sp = header(src)
    dst = bytearray(size)
    dp, n = 0, len(src)
    while dp < size:
        if sp >= n:
            raise ValueError("LZ truncado")
        flags = src[sp]
        sp += 1
        for bit in range(7, -1, -1):
            if dp >= size:
                break
            if sp >= n:
                raise ValueError("LZ truncado")
            if not flags & (1 << bit):
                dst[dp] = src[sp]
                dp += 1
                sp += 1
                continue
            b0 = src[sp]
            needed = 2
            if kind == 0x11 and b0 < 0x20:
                needed = 3 if b0 < 0x10 else 4
            if sp + needed > n:
                raise ValueError("LZ truncado")
            if kind == 0x10:
                b1 = src[sp + 1]
                sp += 2
                cnt = (b0 >> 4) + 3
                dist = ((b0 & 0xF) << 8 | b1) + 1
            else:
                ind = b0 >> 4
                if ind == 0:
                    b1, b2 = src[sp + 1], src[sp + 2]
                    sp += 3
                    cnt = ((b0 & 0xF) << 4 | b1 >> 4) + 0x11
                    dist = ((b1 & 0xF) << 8 | b2) + 1
                elif ind == 1:
                    b1, b2, b3 = src[sp + 1], src[sp + 2], src[sp + 3]
                    sp += 4
                    cnt = ((b0 & 0xF) << 12 | b1 << 4 | b2 >> 4) + 0x111
                    dist = ((b2 & 0xF) << 8 | b3) + 1
                else:
                    b1 = src[sp + 1]
                    sp += 2
                    cnt = ind + 1
                    dist = ((b0 & 0xF) << 8 | b1) + 1
            start = dp - dist
            if start < 0:
                raise ValueError("LZ: referencia antes del inicio")
            cnt = min(cnt, size - dp)
            if dist >= cnt:
                dst[dp:dp + cnt] = dst[start:start + cnt]
                dp += cnt
            else:
                for i in range(cnt):
                    dst[dp] = dst[start + i]
                    dp += 1
    return bytes(dst)


def compress_store(data: bytes) -> bytes:
    """LZ10 válido, solo literales (ver arriba)."""
    n = len(data)
    if n < 1 << 24:
        out = bytearray(bytes((0x10, n & 0xFF, n >> 8 & 0xFF, n >> 16 & 0xFF)))
    else:
        out = bytearray(b"\x10\0\0\0" + struct.pack("<I", n))
    for i in range(0, n, 8):
        out.append(0)
        out += data[i:i + 8]
    while len(out) % 4:
        out.append(0)
    return bytes(out)


def compress_lz10(data: bytes) -> bytes:
    """Compresor LZ10 voraz sencillo (pruebas y archivos pequeños)."""
    n = len(data)
    out = bytearray(bytes((0x10, n & 0xFF, n >> 8 & 0xFF, n >> 16 & 0xFF)))
    pos, table = 0, {}
    while pos < n:
        flag_at = len(out)
        out.append(0)
        for bit in range(7, -1, -1):
            if pos >= n:
                break
            best_len, best_dist = 0, 0
            if pos + 3 <= n:
                for cand in reversed(table.get(data[pos:pos + 3], [])[-16:]):
                    dist = pos - cand
                    if dist > 0x1000:
                        continue
                    ln = 0
                    while ln < 18 and pos + ln < n and data[cand + ln] == data[pos + ln]:
                        ln += 1
                    if ln > best_len:
                        best_len, best_dist = ln, dist
            step = best_len if best_len >= 3 else 1
            for p in range(pos, min(pos + step, n - 2)):
                table.setdefault(data[p:p + 3], []).append(p)
            if best_len >= 3:
                out[flag_at] |= 1 << bit
                out.append((best_len - 3) << 4 | (best_dist - 1) >> 8)
                out.append((best_dist - 1) & 0xFF)
            else:
                out.append(data[pos])
            pos += step
    while len(out) % 4:
        out.append(0)
    return bytes(out)
