"""Formato .pak de Tuna (v1). Ver docs/FORMATO_PAK.md y runtime/src/tuna_pak.c.

Cabecera (64 bytes, little-endian):
  0 'TUNA'  4 u32 version  8 u32 entry_count  12 u32 flags
 16 u64 toc_off  24 u64 toc_size  32 u64 str_off  40 u64 str_size
 48 char game_id[8]  56 u32 profile  60 u32 reserved
Entrada del TOC (40 bytes), ordenadas por key:
  0 u64 key  8 u64 offset  16 u32 stored  20 u32 raw  24 u16 kind  26 u16 codec
 28 u32 name_off  32 u32 crc32(raw)  36 u32 aux
Los datos se alinean a 64 bytes (líneas de caché / mmap).
"""
import os
import struct
import zlib

from .common import crc32

MAGIC = b"TUNA"
VERSION = 1
HDR = struct.Struct("<4sIIIQQQQ8sII")
ENT = struct.Struct("<QQIIHHIII")
assert HDR.size == 64 and ENT.size == 40

K_FILE, K_TEX, K_AUDIO, K_MOVIE, K_SHADER, K_META = 0, 1, 2, 3, 4, 5
C_RAW, C_DEFLATE = 0, 1
KIND_NAME = {0: "file", 1: "tex", 2: "audio", 3: "movie", 4: "shader", 5: "meta"}
PROFILE_RG35XXH = 1
NO_NAME = 0xFFFFFFFF


class PakWriter:
    def __init__(self, path, game_id="", profile=PROFILE_RG35XXH, level=6):
        self.path = path
        self.fh = open(path + ".tmp", "wb")
        self.fh.write(bytes(HDR.size))
        self.entries = {}
        self.strtab = bytearray()
        self.game_id = game_id.encode()[:8]
        self.profile = profile
        self.level = level
        self.raw_total = 0
        self.stored_total = 0

    def __contains__(self, key):
        return key in self.entries

    def add(self, key, data: bytes, kind=K_FILE, name=None, compress=True, aux=0):
        if key in self.entries:
            return False
        codec, payload = C_RAW, data
        if compress and len(data) > 256:
            z = zlib.compress(data, self.level)
            if len(z) < len(data) * 0.9:
                codec, payload = C_DEFLATE, z
        pad = (-self.fh.tell()) % 64
        self.fh.write(bytes(pad))
        off = self.fh.tell()
        mv = memoryview(payload)
        for i in range(0, len(mv), 8 << 20):  # trozos de 8 MiB (/mnt/c en WSL falla con escrituras enormes)
            self.fh.write(mv[i:i + (8 << 20)])
        name_off = NO_NAME
        if name is not None:
            name_off = len(self.strtab)
            self.strtab += name.encode("utf-8") + b"\0"
        self.entries[key] = (key, off, len(payload), len(data), kind, codec,
                             name_off, crc32(data), aux)
        self.raw_total += len(data)
        self.stored_total += len(payload)
        return True

    def close(self):
        toc = b"".join(ENT.pack(*self.entries[k]) for k in sorted(self.entries))
        self.fh.write(bytes((-self.fh.tell()) % 64))
        toc_off = self.fh.tell()
        self.fh.write(toc)
        str_off = self.fh.tell()
        self.fh.write(self.strtab)
        self.fh.seek(0)
        self.fh.write(HDR.pack(MAGIC, VERSION, len(self.entries), 0, toc_off, len(toc),
                               str_off, len(self.strtab), self.game_id.ljust(8, b"\0"),
                               self.profile, 0))
        self.fh.close()
        os.replace(self.path + ".tmp", self.path)


class PakReader:
    def __init__(self, path):
        self.fh = open(path, "rb")
        h = HDR.unpack(self.fh.read(HDR.size))
        if h[0] != MAGIC:
            raise ValueError("no es un .pak de Tuna")
        (_m, self.version, n, _f, toc_off, toc_size, str_off, str_size,
         gid, self.profile, _r) = h
        self.game_id = gid.rstrip(b"\0").decode()
        self.fh.seek(toc_off)
        toc = self.fh.read(toc_size)
        self.fh.seek(str_off)
        self.strtab = self.fh.read(str_size)
        self.entries = [ENT.unpack_from(toc, i * ENT.size) for i in range(n)]
        self.by_key = {e[0]: e for e in self.entries}

    def name(self, e):
        if e[6] == NO_NAME:
            return None
        end = self.strtab.index(b"\0", e[6])
        return self.strtab[e[6]:end].decode()

    def read(self, key):
        e = self.by_key[key]
        self.fh.seek(e[1])
        data = self.fh.read(e[2])
        if e[5] == C_DEFLATE:
            data = zlib.decompress(data)
        if crc32(data) != e[7]:
            raise IOError("CRC incorrecto")
        return data
