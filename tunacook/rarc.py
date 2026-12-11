"""RARC (archivos .arc de JSystem): lectura y parcheo en sitio.

Tuna no reconstruye los .arc: modifica los bytes de cada archivo interno
SIN cambiar su tamaño (p. ej. sustituir texturas por "stubs"), así los
offsets que espera JKRArchive siguen siendo válidos.
"""
import struct
from dataclasses import dataclass, field


@dataclass
class RarcFile:
    path: str
    offset: int  # offset absoluto dentro del archivo RARC
    size: int


@dataclass
class Rarc:
    data: bytearray
    files: list = field(default_factory=list)

    def get(self, f: RarcFile) -> bytes:
        return bytes(self.data[f.offset:f.offset + f.size])

    def put(self, f: RarcFile, payload: bytes):
        if len(payload) != f.size:
            raise ValueError(f"{f.path}: el parche debe conservar el tamaño")
        self.data[f.offset:f.offset + f.size] = payload


def is_rarc(data: bytes) -> bool:
    return len(data) >= 0x40 and data[:4] == b"RARC"


def parse(data: bytes) -> Rarc:
    if not is_rarc(data):
        raise ValueError("no es RARC")
    buf = bytearray(data)
    hdr_size = struct.unpack_from(">I", buf, 0x08)[0]
    data_off = struct.unpack_from(">I", buf, 0x0C)[0] + hdr_size
    info = hdr_size  # bloque de información
    num_nodes, node_off, _num_entries, entry_off, _str_size, str_off = \
        struct.unpack_from(">IIIIII", buf, info)
    node_off += info
    entry_off += info
    str_off += info

    def name_at(o):
        end = buf.index(0, str_off + o)
        return buf[str_off + o:end].decode("shift_jis", "replace")

    nodes = []
    for i in range(num_nodes):
        o = node_off + i * 0x10
        _type, name_o, _hash, count, first = struct.unpack_from(">4sIHHI", buf, o)
        nodes.append((name_at(name_o), count, first))

    out = Rarc(buf)

    def walk(node_idx, prefix, seen):
        if node_idx in seen:
            return
        seen.add(node_idx)
        name, count, first = nodes[node_idx]
        base = f"{prefix}{name}/"
        for e in range(first, first + count):
            o = entry_off + e * 0x14
            _id, _h, flags_name, d_off, d_size = struct.unpack_from(">HHIII", buf, o)
            flags = flags_name >> 24
            nm = name_at(flags_name & 0x00FFFFFF)
            if nm in (".", ".."):
                continue
            if flags & 0x02:  # directorio
                walk(d_off, base, seen)
            else:
                out.files.append(RarcFile(base + nm, data_off + d_off, d_size))

    if nodes:
        walk(0, "", set())
    return out


def build(files: dict) -> bytes:
    """Construye un RARC mínimo (raíz + archivos planos). Solo para pruebas."""
    names = list(files)
    strtab = bytearray(b".\0..\0")
    def addstr(s):
        o = len(strtab)
        strtab.extend(s.encode() + b"\0")
        return o
    root_name = addstr("root")
    entries, blob = [], bytearray()
    for i, n in enumerate(names):
        no = addstr(n)
        entries.append(struct.pack(">HHIIII", i, 0, (0x11 << 24) | no, len(blob), len(files[n]), 0))
        blob += files[n]
        blob += bytes((-len(blob)) % 32)
    entries.append(struct.pack(">HHIIII", 0xFFFF, 0, (0x02 << 24) | 0, 0, 0x10, 0))
    entries.append(struct.pack(">HHIIII", 0xFFFF, 0, (0x02 << 24) | 2, 0xFFFFFFFF, 0x10, 0))
    node = struct.pack(">4sIHHI", b"ROOT", root_name, 0, len(entries), 0)
    strtab += bytes((-len(strtab)) % 32)
    info_hdr = 0x20
    node_off = info_hdr
    entry_off = node_off + 0x20
    str_off = entry_off + len(entries) * 0x14
    str_off += (-str_off) % 32
    info = bytearray(struct.pack(">IIIIII", 1, node_off, len(entries), entry_off,
                                 len(strtab), str_off))
    info += bytes(info_hdr - len(info))
    info += node + bytes(0x20 - len(node))
    info += b"".join(entries)
    info += bytes(str_off - len(info))
    info += strtab
    info += bytes((-len(info)) % 32)
    hdr_size = 0x20
    total = hdr_size + len(info) + len(blob)
    hdr = struct.pack(">4sIIIIIII", b"RARC", total, hdr_size, len(info),
                      len(blob), len(blob), 0, 0)
    return hdr + bytes(info) + bytes(blob)
