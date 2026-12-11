"""U8 (archivos .arc de Nintendo/nw4r, los de Skyward Sword): lectura y
parcheo en sitio, con la misma filosofía que `rarc.py`: no se reconstruye el
archivo, se sustituyen bytes de cada archivo interno SIN cambiar su tamaño
(stubs de textura), así los offsets que espera EGG::Archive siguen valiendo.

Formato (big-endian):
  0x00 magic 0x55AA382D | 0x04 offset de los nodos (0x20) | 0x08 tamaño de
  nodos + nombres | 0x0C offset de datos
  nodo (12 bytes): tipo u8 (0 archivo, 1 carpeta), offset del nombre u24,
  archivo: offset de datos u32, tamaño u32 | carpeta: padre u32, siguiente u32
  El nodo 0 es la raíz; su "siguiente" es el número total de nodos.
"""
import struct
from dataclasses import dataclass, field

MAGIC = 0x55AA382D


@dataclass
class U8File:
    path: str
    offset: int
    size: int


@dataclass
class U8:
    data: bytearray
    files: list = field(default_factory=list)

    def get(self, f: U8File) -> bytes:
        return bytes(self.data[f.offset:f.offset + f.size])

    def put(self, f: U8File, payload: bytes):
        if len(payload) != f.size:
            raise ValueError(f"{f.path}: el parche debe conservar el tamaño")
        self.data[f.offset:f.offset + f.size] = payload


def is_u8(data: bytes) -> bool:
    return len(data) >= 0x20 and struct.unpack_from(">I", data, 0)[0] == MAGIC


def parse(data: bytes) -> U8:
    if not is_u8(data):
        raise ValueError("no es U8")
    node_off = struct.unpack_from(">I", data, 4)[0]
    total = struct.unpack_from(">I", data, node_off + 8)[0]
    if total == 0 or node_off + total * 12 > len(data):
        raise ValueError("U8: tabla de nodos inválida")
    str_off = node_off + total * 12

    def name_at(o):
        end = data.index(b"\0", str_off + o)
        return data[str_off + o:end].decode("ascii", "replace")

    arc = U8(bytearray(data))
    # pila de (índice donde termina la carpeta, ruta)
    stack = [(total, "")]
    for i in range(1, total):
        while stack and i >= stack[-1][0]:
            stack.pop()
        prefix = stack[-1][1] if stack else ""
        word, a, b = struct.unpack_from(">III", data, node_off + i * 12)
        kind, name = word >> 24, name_at(word & 0xFFFFFF)
        path = f"{prefix}{name}"
        if kind == 1:
            stack.append((b, path + "/"))
        else:
            if a + b > len(data):
                raise ValueError(f"U8: {path} se sale del archivo")
            arc.files.append(U8File(path, a, b))
    return arc


def build(files: dict) -> bytes:
    """U8 plano (raíz + archivos, con carpetas por '/'). Para pruebas."""
    # árbol de carpetas ordenado, como lo escribe la herramienta de Nintendo
    tree = {}
    for path, payload in files.items():
        node = tree
        parts = path.split("/")
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = payload
    nodes, names = [], bytearray(b"\0")
    blobs = []

    def addname(s):
        o = len(names)
        names.extend(s.encode() + b"\0")
        return o

    def walk(node, parent):
        for name in sorted(node):
            v = node[name]
            if isinstance(v, dict):
                idx = len(nodes)
                nodes.append([1, addname(name), parent, 0])
                walk(v, idx)
                nodes[idx][3] = len(nodes)
            else:
                nodes.append([0, addname(name), len(blobs), len(v)])
                blobs.append(v)

    nodes.append([1, 0, 0, 0])
    walk(tree, 0)
    nodes[0][3] = len(nodes)
    node_off = 0x20
    meta = len(nodes) * 12 + len(names)
    data_off = (node_off + meta + 0x1F) & ~0x1F
    out = bytearray(data_off)
    struct.pack_into(">IIII", out, 0, MAGIC, node_off, meta, data_off)
    pos = data_off
    offs = []
    for b in blobs:
        offs.append(pos)
        out += b
        pos += len(b)
        pad = (-pos) & 0x1F
        out += bytes(pad)
        pos += pad
    for i, (kind, name, a, b) in enumerate(nodes):
        if kind == 0:
            a = offs[a]
        struct.pack_into(">III", out, node_off + i * 12, kind << 24 | name, a, b)
    out[node_off + len(nodes) * 12:node_off + len(nodes) * 12 + len(names)] = names
    return bytes(out)
