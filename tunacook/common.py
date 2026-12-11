"""Utilidades compartidas por el cocinador de Tuna.

Las claves y el hash de rutas DEBEN coincidir con runtime/src/tuna_pak.c.
"""
import struct
import zlib

FNV_OFFSET = 0xCBF29CE484222325
FNV_PRIME = 0x100000001B3
MASK64 = 0xFFFFFFFFFFFFFFFF
TEX_TAG = 1 << 63


def norm_path(path: str) -> str:
    """Normaliza una ruta del disco: minúsculas, '/' y sin '/' inicial."""
    p = path.replace("\\", "/").lower()
    while p.startswith("/"):
        p = p[1:]
    while "//" in p:
        p = p.replace("//", "/")
    return p


def fnv1a64(data: bytes) -> int:
    h = FNV_OFFSET
    for b in data:
        h ^= b
        h = (h * FNV_PRIME) & MASK64
    return h


def path_key(path: str) -> int:
    """Clave de archivo: FNV-1a 64 de la ruta normalizada, bit 63 en 0."""
    return fnv1a64(norm_path(path).encode("utf-8")) & ~TEX_TAG & MASK64


def tex_key(crc: int, fmt: int, w: int, h: int) -> int:
    """Clave de textura: bit 63 | crc32<<24 | fmt<<20 | (w-1)<<10 | (h-1)."""
    return (TEX_TAG | ((crc & 0xFFFFFFFF) << 24) | ((fmt & 0xF) << 20)
            | (((w - 1) & 0x3FF) << 10) | ((h - 1) & 0x3FF)) & MASK64


def crc32(data: bytes, seed: int = 0) -> int:
    return zlib.crc32(data, seed) & 0xFFFFFFFF


def be16(b, o):
    return struct.unpack_from(">H", b, o)[0]


def be32(b, o):
    return struct.unpack_from(">I", b, o)[0]


def bes16(b, o):
    return struct.unpack_from(">h", b, o)[0]


def log(msg: str):
    print(f"[tuna] {msg}", flush=True)


def pool_context():
    """Contexto para ProcessPoolExecutor.

    Python 3.14 cambió el método por defecto de Linux de "fork" a
    "forkserver", que vuelve a importar el __main__ del que llama: con un
    script sin `if __name__ == "__main__"` (las pruebas) el servidor corre
    el script entero otra vez y muere ("Connection reset by peer"). Con fork,
    como hasta 3.13, los trabajadores no importan nada. En Windows no hay
    fork y queda el método por defecto (spawn).
    """
    import multiprocessing
    if "fork" in multiprocessing.get_all_start_methods():
        return multiprocessing.get_context("fork")
    return None
