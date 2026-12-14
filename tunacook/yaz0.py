"""Yaz0 (compresión LZ de Nintendo): descompresión y compresión rápida.

Descomprimir en la PC ahorra CPU en la consola: el A53 ya no tiene que
desempaquetar Yaz0 en cada carga, solo inflar deflate (mucho más rápido
y con zlib optimizado para NEON).
"""
import struct


def is_yaz0(data: bytes) -> bool:
    return len(data) >= 16 and data[:4] == b"Yaz0"


def decompress(src: bytes) -> bytes:
    if not is_yaz0(src):
        raise ValueError("no es Yaz0")
    size = struct.unpack_from(">I", src, 4)[0]
    # Una referencia larga genera como máximo 273 bytes por tres de entrada.
    if size > (len(src) - 16) * 91:
        raise ValueError("Yaz0 truncado")
    dst = bytearray(size)
    sp, dp = 16, 0
    n = len(src)
    while dp < size:
        if sp >= n:
            raise ValueError("Yaz0 truncado")
        code = src[sp]
        sp += 1
        for bit in range(7, -1, -1):
            if dp >= size:
                break
            if sp >= n:
                raise ValueError("Yaz0 truncado")
            if code & (1 << bit):
                dst[dp] = src[sp]
                dp += 1
                sp += 1
            else:
                if sp + 2 > n:
                    raise ValueError("Yaz0 truncado")
                b1, b2 = src[sp], src[sp + 1]
                sp += 2
                dist = ((b1 & 0x0F) << 8 | b2) + 1
                cnt = b1 >> 4
                if cnt == 0:
                    if sp >= n:
                        raise ValueError("Yaz0 truncado")
                    cnt = src[sp] + 0x12
                    sp += 1
                else:
                    cnt += 2
                start = dp - dist
                if start < 0 or cnt > size - dp:
                    raise ValueError("Yaz0: referencia fuera de la salida")
                if dist >= cnt:
                    dst[dp:dp + cnt] = dst[start:start + cnt]
                    dp += cnt
                else:
                    for i in range(cnt):
                        dst[dp] = dst[start + i]
                        dp += 1
    return bytes(dst)


def compress_store(data: bytes) -> bytes:
    """Yaz0 válido sin compresión real (todo literales). Útil para pruebas
    y para cuando el juego exige Yaz0 pero queremos carga instantánea."""
    out = bytearray(b"Yaz0" + struct.pack(">I", len(data)) + bytes(8))
    for i in range(0, len(data), 8):
        chunk = data[i:i + 8]
        out.append((0xFF << (8 - len(chunk))) & 0xFF)
        out += chunk
    return bytes(out)
