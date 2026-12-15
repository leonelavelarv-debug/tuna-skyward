"""Paquete complementario de texturas para el runtime de Skyward en H700.

El índice al final apunta a niveles contiguos que GLES puede consumir
directamente. Se mantienen los recursos originales como respaldo.
"""
import ctypes
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from collections import Counter

from . import disc, gxtex as gx, lz, rarc, texenc as enc, texscan, u8, yaz0

HEADER = struct.Struct("<8sQIIQ")
ENTRY = struct.Struct("<QQQHHHBB")
MAGIC = b"TUNAGX01"
MAX_ENTRIES = 262144
EXT = (".arc", ".szs", ".lz", ".brres", ".brtex", ".brmdl", ".bti", ".tpl", ".bmd", ".bdl")
PALETTES = {gx.C4: 16, gx.C8: 256, gx.C14X2: 16384}


def native_hash(tmp):
    cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
    if not cc or sys.byteorder != "little":
        raise RuntimeError("Usa WSL x86-64 con gcc instalado para generar las claves de Tuna GX")
    lib = Path(tmp)/"gxhash.so"
    subprocess.run([cc, "-O3", "-fPIC", "-shared", str(Path(__file__).with_name("gxhash.c")),
                    "-o", str(lib)], check=True)
    fn = ctypes.CDLL(str(lib)).gxhash
    fn.argtypes = (ctypes.c_char_p, ctypes.c_size_t)
    fn.restype = ctypes.c_uint64
    return lambda b: fn(b, len(b))


def resources(name, data, depth=0):
    if depth > 10:
        raise ValueError("archivos anidados a más de 10 niveles")
    if yaz0.is_yaz0(data):
        if len(data) < 16 or int.from_bytes(data[4:8], "big") > 256*1024**2:
            raise ValueError("cabecera Yaz0 inválida")
        data = yaz0.decompress(data)
    elif name.lower().endswith(".lz") and lz.is_lz(data):
        data = lz.decompress(data)
        name = name[:-3]
    container = u8 if u8.is_u8(data) else rarc if rarc.is_rarc(data) else None
    if container:
        arc = container.parse(data)
        for f in arc.files:
            yield from resources(name+":"+f.path, arc.get(f), depth+1)
    else:
        for ref in texscan.scan(name, data):
            yield ref, data


class Encoder:
    def __init__(self, mode):
        self.mode = mode
        self.context = None
        if mode in ("auto", "astc"):
            try:
                import astc_encoder as astc
            except ImportError:
                if not enc.ASTCENC:
                    if mode == "astc":
                        raise RuntimeError("Instala astcenc o elige --color etc2")
                    self.mode = "etc2"
                    return
            else:
                self.astc = astc
                self.context = astc.ASTCContext(astc.ASTCConfig(astc.ASTCProfile.LDR, 4, 4))
                self.swizzle = astc.ASTCSwizzle.from_str("RGBA")
            self.mode = "astc"

    def codec(self, ref, images):
        if ref.fmt in (gx.I4, gx.I8):
            return enc.F_R8
        if ref.fmt in (gx.IA4, gx.IA8):
            return enc.F_RG8
        if ref.fmt == gx.RGB565:
            return enc.F_RGB565
        # Conservar bordes, máscaras, UI y mapas de datos sin pérdidas.
        if (ref.fmt == gx.CMPR and ref.w*ref.h >= 4096 and self.mode != "exacto"
                and all((im[..., 3] == 255).all() for im in images)):
            return enc.F_ASTC4 if self.mode == "astc" else enc.F_ETC2RGB
        return enc.F_RGBA8

    def encode(self, im, codec):
        if codec == enc.F_ASTC4 and self.context:
            h, w = im.shape[:2]
            src = self.astc.ASTCImage(self.astc.ASTCType.U8, w, h, data=im.tobytes())
            return self.context.compress(src, self.swizzle)
        return enc.encode_level(im, codec, {})


def level_bytes(codec, w, h):
    if codec in (enc.F_ASTC4, enc.F_ETC2RGB):
        return ((w+3)//4)*((h+3)//4)*(16 if codec == enc.F_ASTC4 else 8)
    return w*h*{enc.F_RGBA8: 4, enc.F_RGB565: 2, enc.F_RG8: 2, enc.F_R8: 1}[codec]


class Pack:
    def __init__(self, out, hash_fn, mode):
        self.out, self.hash, self.encoder = out, hash_fn, Encoder(mode)
        self.rows = {}
        self.stats = Counter()
        self.formats = Counter()
        self.out.write(bytes(HEADER.size))

    def add(self, ref, buf):
        w, h, fmt = ref.w, ref.h, ref.fmt
        if not (1 <= w <= 1024 and 1 <= h <= 1024 and 1 <= ref.levels <= max(w,h).bit_length()):
            raise ValueError("dimensiones o niveles inválidos")
        tlut, mix, tag = None, 0, fmt
        if fmt in PALETTES:
            count = PALETTES[fmt]
            if (ref.tlut_off is None or ref.tlut_off < 0 or ref.tlut_count < count
                    or ref.tlut_fmt not in (0,1,2)):
                self.stats["paleta_incompleta"] += 1
                return
            pal = buf[ref.tlut_off:ref.tlut_off+count*2]
            if len(pal) != 2*count:
                raise ValueError("paleta truncada")
            tlut = gx.decode_tlut(pal, ref.tlut_fmt, count)
            mix = (self.hash(pal)*31) & 0xffffffffffffffff
            tag |= ref.tlut_fmt << 8
        raw = bytes(buf[ref.data_off:ref.data_off+ref.full_size])
        if ref.data_off < 0 or len(raw) != ref.full_size:
            raise ValueError("cadena de texturas truncada")
        def key(n, size):
            return (self.hash(raw[:size]) ^ mix, ref.w, ref.h, tag, n)
        if key(ref.levels, len(raw)) in self.rows:
            self.stats["duplicadas"] += 1
            return
        images, keys = [], []
        cursor = 0
        for level in range(1, ref.levels+1):
            end = cursor + gx.level_size(fmt, w, h)
            images.append(gx.decode(raw[cursor:end], fmt, w, h, tlut, gx_transparent=True))
            keys.append(key(level, end))
            cursor, w, h = end, max(1,w//2), max(1,h//2)
        codec = self.encoder.codec(ref, images)
        blobs = [self.encoder.encode(im, codec) for im in images]
        if any(len(b) != level_bytes(codec, im.shape[1], im.shape[0]) for b, im in zip(blobs,images)):
            raise RuntimeError("el codificador devolvió un tamaño de nivel inesperado")
        payload = b"".join(blobs)
        self.out.write(bytes(-self.out.tell() % 16))
        offset = self.out.tell()
        self.out.write(payload)
        # GX puede pedir solo los primeros niveles. Nunca se regeneran mipmaps.
        size = 0
        for k, blob in zip(keys, blobs):
            size += len(blob)
            self.rows.setdefault(k, (offset, self.hash(payload[:size]), codec))
        self.stats["texturas"] += 1
        self.stats["bytes_rgba8"] += sum(im.nbytes for im in images)
        self.stats["bytes_gpu"] += len(payload)
        self.formats[enc.FMT_NAME[codec]] += 1

    def finish(self):
        if not self.rows or len(self.rows) > MAX_ENTRIES:
            raise ValueError(f"número de entradas no válido ({len(self.rows)}), se conserva el paquete anterior")
        index = b"".join(ENTRY.pack(key, off, check, w,h,tag,n,codec)
                         for (key,w,h,tag,n),(off,check,codec) in sorted(self.rows.items()))
        offset = self.out.tell()
        self.out.write(index)
        self.out.seek(0)
        self.out.write(HEADER.pack(MAGIC, offset, len(self.rows), 0, self.hash(index)))
        return dict(self.stats, formatos=dict(self.formats), color=self.encoder.mode,
                    entradas=len(self.rows), bytes_archivo=offset+len(index))


def build(root, output, mode="auto"):
    root, output = Path(root), Path(output)
    if disc.game_id(root) != "SOUP01" or not (root/"files").is_dir():
        raise ValueError("Se necesita la carpeta DATA de SOUP01 con sys/boot.bin y files/")
    if output.resolve().is_relative_to(root.resolve()):
        raise ValueError("El paquete debe ir fuera del disco original")
    output.parent.mkdir(parents=True, exist_ok=True)
    errors = []
    bad = (ValueError, IndexError, struct.error, OverflowError, KeyError)
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory(dir=output.parent) as work:
        path = Path(work)/"texturas.tgx"
        with path.open("wb") as out:
            pack = Pack(out, native_hash(tmp), mode)
            print(f"Texturas GPU SOUP01, color {pack.encoder.mode}", flush=True)
            for p in sorted((root/"files").rglob("*")):
                if not p.name.lower().endswith(EXT) or p.name.lower()=="rels.arc" or not p.is_file():
                    continue
                try:
                    for ref, buf in resources(str(p.relative_to(root)), p.read_bytes()):
                        try:
                            pack.add(ref, buf)
                        except bad as exc:
                            errors.append(f"{ref.origin}: {exc}")
                except bad as exc:
                    errors.append(f"{p.name}: {exc}")
                pack.stats["archivos"] += 1
                if pack.stats["archivos"] % 50 == 0:
                    print(f'{pack.stats["archivos"]} archivos, {len(pack.rows)} entradas', flush=True)
            report = pack.finish()
        report["avisos"] = errors
        path.replace(output)
    Path(str(output)+".json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")
    print(f'{report["texturas"]} texturas, {report["bytes_gpu"]:,} bytes GPU frente a '
          f'{report["bytes_rgba8"]:,} RGBA8, {len(errors)} avisos. {output}')
    return report
