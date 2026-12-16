"""Pruebas de la base de Skyward Sword (sin datos de Nintendo): LZ10/LZ11, U8,
TEX0/PLT0 de BRRES, cocinado de un *.arc.LZ, pre-enlazado de RELs y el plan
de sustituciones."""
import json
import os
import random
import re
import struct
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from tunacook import cook, gxtex, lz, texscan, u8  # noqa: E402
from tunacook.common import path_key  # noqa: E402
from tunacook.pak import PakReader  # noqa: E402
import hashlib  # noqa: E402
import rel_prelink  # noqa: E402
import ss_inventario  # noqa: E402
import ss_puerto_simbolos as puerto  # noqa: E402
import ss_informe_traduccion as informe  # noqa: E402
import ss_proyecto  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "tools", "runtime"))
import xref_gaddr  # noqa: E402
import ss_runtime  # noqa: E402

rnd = random.Random(7)


def lz11_encode(ops, size):
    """ops: ('lit', bytes) | ('ref', dist, cnt). Codifica cada forma de LZ11 a mano."""
    out = bytearray(bytes((0x11, size & 0xFF, size >> 8 & 0xFF, size >> 16 & 0xFF)))
    tokens = []
    for op in ops:
        if op[0] == "lit":
            tokens += [(False, bytes([b])) for b in op[1]]
        else:
            _, dist, cnt = op
            d = dist - 1
            if cnt <= 0x10:
                t = bytes(((cnt - 1) << 4 | d >> 8, d & 0xFF))
            elif cnt <= 0x110:
                c = cnt - 0x11
                t = bytes((c >> 4, (c & 0xF) << 4 | d >> 8, d & 0xFF))
            else:
                c = cnt - 0x111
                t = bytes((0x10 | c >> 12, c >> 4 & 0xFF, (c & 0xF) << 4 | d >> 8, d & 0xFF))
            tokens.append((True, t))
    for i in range(0, len(tokens), 8):
        grp = tokens[i:i + 8]
        out.append(sum(1 << (7 - j) for j, (ref, _) in enumerate(grp) if ref))
        for _, t in grp:
            out += t
    return bytes(out)


def brres(subfiles):
    """subfiles: [(carpeta, nombre, bytes del subarchivo con su encabezado)].
    Escribe los offsets relativos como lo hace nw4r (grupo -> subarchivo)."""
    folders = {}
    for folder, name, blob in subfiles:
        folders.setdefault(folder, []).append((name, blob))
    out = bytearray(0x10)
    root = len(out)
    out += b"root" + bytes(4)
    groups = []  # (offset del grupo, [(nombre, offset destino absoluto)])

    def new_group(n):
        g = len(out)
        out.extend(bytes(8 + (n + 1) * 16))
        struct.pack_into(">II", out, g, 8 + (n + 1) * 16, n)
        return g

    rg = new_group(len(folders))
    fgroups = {f: new_group(len(v)) for f, v in folders.items()}
    groups.append((rg, [(f, fgroups[f]) for f in folders]))
    name_fixups = []
    for f, items in folders.items():
        targets = []
        for name, blob in items:
            while len(out) % 32:
                out.append(0)
            o = len(out)
            out += blob
            targets.append((name, o))
            name_fixups.append((o, name))
        groups.append((fgroups[f], targets))
    strings = {}
    for name in [n for _, items in groups for n, _ in items]:
        if name not in strings:
            out += struct.pack(">I", len(name))
            strings[name] = len(out)
            out += name.encode() + b"\0"
            while len(out) % 4:
                out.append(0)
    for g, items in groups:
        for i, (name, target) in enumerate(items, start=1):
            struct.pack_into(">ii", out, g + 8 + i * 16 + 8, strings[name] - g, target - g)
    for sub, name in name_fixups:
        struct.pack_into(">i", out, sub + 0x14, strings[name] - sub)
    struct.pack_into(">4sHHIHH", out, 0, b"bres", 0xFEFF, 0, len(out), root, 1)
    struct.pack_into(">I", out, root + 4, len(out) - root)
    return bytes(out)


def tex0(fmt, w, h, data):
    hdr = bytearray(0x40)
    struct.pack_into(">4sIIiiiIHHII", hdr, 0, b"TEX0", 0x40 + len(data), 3, 0, 0x40, 0,
                     1 if fmt in gxtex.PALETTED else 0, w, h, fmt, 1)
    return bytes(hdr) + data


def plt0(fmt, colors):
    hdr = bytearray(0x40)
    struct.pack_into(">4sIIiiiIH", hdr, 0, b"PLT0", 0x40 + len(colors), 3, 0, 0x40, 0, fmt, len(colors) // 2)
    return bytes(hdr) + colors


def make_brres():
    i8 = bytes(rnd.randrange(256) for _ in range(32))            # I8 8x4
    c8 = bytes(rnd.randrange(16) for _ in range(32))             # C8 8x4, índices < 16
    pal = b"".join(struct.pack(">H", rnd.randrange(65536)) for _ in range(16))  # RGB565
    return brres([("Textures(NW4R)", "suelo", tex0(gxtex.I8, 8, 4, i8)),
                  ("Textures(NW4R)", "hierba", tex0(gxtex.C8, 8, 4, c8)),
                  ("Palettes(NW4R)", "hierba", plt0(1, pal))])


# ------------------------------------------------------------------ REL --
def make_rel(mid, text, data, bss, relocs, prolog=(0, 0)):
    """relocs: {módulo: [(sección, offset, tipo, sección destino, addend)]}"""
    nsec = 4
    hdr = 0x4C
    sec_off = hdr
    pos = sec_off + nsec * 8
    pos = (pos + 31) & ~31
    text_off = pos
    pos += len(text)
    pos = (pos + 7) & ~7
    data_off = pos
    pos += len(data)
    imp_off = (pos + 3) & ~3
    imp = bytearray()
    rel_blob = bytearray()
    rel_start = imp_off + len(relocs) * 8
    for module, lst in relocs.items():
        imp += struct.pack(">II", module, rel_start + len(rel_blob))
        cur_sec, cur = None, 0
        for sec, off, typ, tsec, add in sorted(lst):
            if sec != cur_sec:
                rel_blob += struct.pack(">HBBI", 0, 202, sec, 0)
                cur_sec, cur = sec, 0
            rel_blob += struct.pack(">HBBI", off - cur, typ, tsec, add)
            cur = off
        rel_blob += struct.pack(">HBBI", 0, 203, 0, 0)
    out = bytearray(rel_start + len(rel_blob))
    struct.pack_into(">12I", out, 0, mid, 0, 0, nsec, sec_off, 0, 0, 3, bss, rel_start, imp_off, len(imp))
    out[0x30:0x34] = bytes((prolog[0], 0, 0, 0))
    struct.pack_into(">3I", out, 0x34, prolog[1], 0, 0)
    struct.pack_into(">III", out, 0x40, 32, 8, 0)
    secs = [(0, 0), (text_off | 1, len(text)), (data_off, len(data)), (0, bss)]
    for i, (o, s) in enumerate(secs):
        struct.pack_into(">II", out, sec_off + i * 8, o, s)
    out[text_off:text_off + len(text)] = text
    out[data_off:data_off + len(data)] = data
    out[imp_off:imp_off + len(imp)] = imp
    out[rel_start:] = rel_blob
    return bytes(out)


def make_dol():
    d = bytearray(0x100)
    offs, addrs, sizes = [0] * 18, [0] * 18, [0] * 18
    offs[0], addrs[0], sizes[0] = 0x100, 0x80004000, 0x200
    offs[7], addrs[7], sizes[7] = 0x300, 0x80300000, 0x20
    d += bytes(0x220)
    struct.pack_into(">18I", d, 0, *offs)
    struct.pack_into(">18I", d, 0x48, *addrs)
    struct.pack_into(">18I", d, 0x90, *sizes)
    struct.pack_into(">3I", d, 0xD8, 0x80400000, 0x100, 0x80004000)
    return bytes(d)


def dol_read(dol, addr, n):
    offs = struct.unpack_from(">18I", dol, 0)
    addrs = struct.unpack_from(">18I", dol, 0x48)
    sizes = struct.unpack_from(">18I", dol, 0x90)
    for o, a, s in zip(offs, addrs, sizes):
        if s and a <= addr and addr + n <= a + s:
            return dol[o + addr - a:o + addr - a + n]
    raise KeyError(hex(addr))


def bl_target(word, at):
    d = word & 0x03FFFFFC
    if d & 0x02000000:
        d -= 0x04000000
    return (at + d) & 0xFFFFFFFF


# ------------------------------------------------------ puerto SOUE01->SOUP01 --
def read_text(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


BLR = 0x4E800020


def code_word(r):
    while True:
        if r.random() < 0.05:
            return BLR                                  # retornos tempranos
        w = r.getrandbits(32)
        if not puerto.is_end(w):
            return w


def func_body(r, size):
    return b"".join(struct.pack(">I", code_word(r)) for _ in range(size // 4 - 1)) + struct.pack(">I", BLR)


def layout_code(bodies, base):
    """Funciones alineadas a 16, como en Skyward Sword. -> (bytes, [direcciones])"""
    out, addrs = bytearray(), []
    for b in bodies:
        while len(out) % 16:
            out += b"\0\0\0\0"
        addrs.append(base + len(out))
        out += b
    return bytes(out), addrs


def us_config(tmp, text_funcs, rels):
    """config/SOUE01 sintético: symbols.txt, splits.txt, config.yml y rels/."""
    cfg = os.path.join(tmp, "SOUE01")
    os.makedirs(cfg)
    with open(os.path.join(cfg, "symbols.txt"), "w") as fh:
        for k, (a, s) in enumerate(text_funcs):
            fh.write(f"fn_{k} = .text:0x{a:08X}; // type:function size:0x{s:X} scope:global\n")
        fh.write("dato = .data:0x80300000; // type:object size:0x4\n")
    with open(os.path.join(cfg, "splits.txt"), "w") as fh:
        fh.write("Sections:\n\t.text       type:code align:32\n\t.data       type:data align:32\n\n")
        half = len(text_funcs) // 2
        for name, part in (("juego/a.cpp", text_funcs[:half]), ("revolution/gx/GXAttr.c", text_funcs[half:])):
            fh.write(f"{name}:\n\t.text       start:0x{part[0][0]:08X} end:0x{part[-1][0] + part[-1][1]:08X}\n\n")
    with open(os.path.join(cfg, "config.yml"), "w") as fh:
        fh.write("object: orig/SOUE01/sys/main.dol\nhash: 0\nmodules:\n")
        for name, (rel_bytes, funcs) in rels.items():
            fh.write(f"- object: orig/SOUE01/files/rels.arc:rels/{name}.rel\n"
                     f"  hash: {hashlib.sha1(rel_bytes).hexdigest()}\n\n")
            d = os.path.join(cfg, "rels", name)
            os.makedirs(d)
            with open(os.path.join(d, "symbols.txt"), "w") as f2:
                for k, (o, s) in enumerate(funcs):
                    f2.write(f"{name}_f{k} = .text:0x{o:08X}; // type:function size:0x{s:X}\n")
            with open(os.path.join(d, "splits.txt"), "w") as f2:
                f2.write("Sections:\n\t.text       type:code align:16\n\t.data       type:data align:8\n"
                         "\t.bss        type:bss align:8\n\n"
                         f"REL/{name}.cpp:\n\t.text       start:0x00000000 end:0x{funcs[-1][0] + funcs[-1][1]:08X}\n")
    return cfg


def dol_with_text(text, base=0x80006000):
    d = bytearray(make_dol())
    struct.pack_into(">I", d, 0x00, len(d))
    struct.pack_into(">I", d, 0x48, base)
    struct.pack_into(">I", d, 0x90, len(text))
    return bytes(d) + text


class Skyward(unittest.TestCase):
    def test_lz10(self):
        for data in (b"", b"abc", bytes(rnd.randrange(4) for _ in range(5000)),
                     b"skyward sword " * 300 + bytes(range(256))):
            self.assertEqual(lz.decompress(lz.compress_lz10(data)) if data else b"", data)
            if data:
                self.assertEqual(lz.decompress(lz.compress_store(data)), data)
                self.assertTrue(lz.is_lz(lz.compress_store(data)))

    def test_lz11_tres_formas(self):
        expect = bytearray(b"ABCD")
        ops = [("lit", b"ABCD")]
        for dist, cnt in ((4, 5), (3, 0x20), (8, 0x200)):
            ops.append(("ref", dist, cnt))
            for _ in range(cnt):
                expect.append(expect[-dist])
        ops.append(("lit", b"Z"))
        expect += b"Z"
        self.assertEqual(lz.decompress(lz11_encode(ops, len(expect))), bytes(expect))

    def test_u8(self):
        files = {"g3d/stage.brres": b"x" * 40, "g3d/obj/a.bin": b"hola", "dat/b.bin": bytes(range(70)),
                 "raiz.txt": b"r"}
        arc = u8.parse(u8.build(files))
        got = {f.path: arc.get(f) for f in arc.files}
        self.assertEqual(got, files)
        f = [x for x in arc.files if x.path == "g3d/obj/a.bin"][0]
        arc.put(f, b"adio")
        self.assertEqual(u8.parse(bytes(arc.data)).get(f), b"adio")
        with self.assertRaises(ValueError):
            arc.put(f, b"no cabe")

    def test_tex0_plt0(self):
        b = make_brres()
        refs = texscan.scan("stage.brres", b)
        self.assertEqual(sorted(r.origin for r in refs), ["stage.brres#hierba", "stage.brres#suelo"])
        c8 = [r for r in refs if r.fmt == gxtex.C8][0]
        self.assertEqual((c8.w, c8.h, c8.tlut_count, c8.tlut_fmt), (8, 4, 16, 1))
        img = gxtex.decode(b[c8.data_off:], c8.fmt, c8.w, c8.h,
                           gxtex.decode_tlut(b[c8.tlut_off:], c8.tlut_fmt, c8.tlut_count))
        self.assertEqual(img.shape, (4, 8, 4))
        # stub en el sitio de los datos de la textura
        buf = bytearray(b)
        out = cook.cook_textures("stage.brres", buf, cook.load_json("profiles", "rg35xxh"), stub=True)
        self.assertEqual(len([o for o in out if o[0]]), 2)
        for r in refs:
            self.assertEqual(bytes(buf[r.data_off:r.data_off + 8]), cook.STUB_MAGIC)

    def test_cocinado_arc_lz(self):
        stage = u8.build({"g3d/stage.brres": make_brres(), "dat/otra.bin": b"\x10\0\0\0nada"})
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "files", "Stage", "F000"))
            os.makedirs(os.path.join(tmp, "sys"))
            p = os.path.join(tmp, "files", "Stage", "F000", "F000_stg_l0.arc.LZ")
            with open(p, "wb") as fh:
                fh.write(lz.compress_lz10(stage))
            with open(os.path.join(tmp, "files", "rels.arc"), "wb") as fh:
                fh.write(u8.build({"rels/d_a_testNP.rel": b"\0" * 64}))
            pak = os.path.join(tmp, "skyward.pak")
            rep = cook.cook(tmp, pak, "SOUE01", jobs=1)
            self.assertEqual(rep["recipe"], "The Legend of Zelda: Skyward Sword")
            self.assertEqual(len(rep["textures"]), 2, rep["errors"])
            r = PakReader(pak)
            self.addCleanup(r.fh.close)
            got = r.read(path_key("Stage/F000/F000_stg_l0.arc.LZ"))
            self.assertTrue(lz.is_lz(got))
            self.assertEqual(lz.decompress(got), stage)  # sin stubs: idéntico salvo la compresión
            self.assertEqual(r.read(path_key("rels.arc"))[:4], b"\x55\xaa\x38\x2d")

    def _rels(self):
        nop = 0x60000000
        text_a = struct.pack(">4I", 0x48000001, 0x3C600000, 0x38630000, 0x4E800020)
        rel_a = make_rel(5, text_a, bytes(8), 16, {
            5: [(1, 6, 6, 2, 4), (1, 10, 4, 2, 4), (2, 0, 1, 1, 12)],
            0: [(1, 0, 10, 0, 0x80004100), (2, 4, 1, 0, 0x80300010)]}, prolog=(1, 12))
        text_b = struct.pack(">2I", 0x48000001, nop)
        rel_b = make_rel(6, text_b, bytes(4), 0, {5: [(1, 0, 10, 1, 0), (2, 0, 1, 2, 0)]})
        return [rel_prelink.Rel("d_a_aNP", rel_a), rel_prelink.Rel("d_a_bNP", rel_b)]

    def test_rel_prelink(self):
        dol, slots, _ = rel_prelink.prelink(make_dol(), self._rels(), 0x81800000, 0x82400000)
        mods = {m["nombre"]: m for m in slots["modulos"]}
        sec = {n: {s["indice"]: int(s["dir"], 16) for s in m["secciones"]} for n, m in mods.items()}
        ta, da, tb, db = sec["d_a_aNP"][1], sec["d_a_aNP"][2], sec["d_a_bNP"][1], sec["d_a_bNP"][2]
        self.assertEqual(ta, 0x81800000)
        self.assertEqual(tb, 0x81800020)
        self.assertGreaterEqual(da, int(slots["codigo_hasta"], 16))
        w = struct.unpack(">4I", dol_read(dol, ta, 16))
        self.assertEqual(bl_target(w[0], ta), 0x80004100)                   # bl al DOL
        hi, lo = w[1] & 0xFFFF, w[2] & 0xFFFF
        self.assertEqual(((hi << 16) + (lo - 0x10000 if lo & 0x8000 else lo)) & 0xFFFFFFFF, da + 4)
        self.assertEqual(struct.unpack(">2I", dol_read(dol, da, 8)), (ta + 12, 0x80300010))
        self.assertEqual(bl_target(struct.unpack(">I", dol_read(dol, tb, 4))[0], tb), ta)  # entre módulos
        self.assertEqual(struct.unpack(">I", dol_read(dol, db, 4))[0], da)
        self.assertEqual(mods["d_a_aNP"]["prolog"], f"{ta + 12:08X}")
        self.assertEqual([b["tam"] for b in mods["d_a_aNP"]["bss"]], [16])
        hdr = dol_read(dol, int(mods["d_a_aNP"]["encabezado"], 16), 0x4C + 32)
        self.assertEqual(struct.unpack_from(">II", hdr, 0x4C + 8), (ta | 1, 16))  # sección enlazada
        self.assertEqual(slots["estadisticas"]["bl_al_dol"], 1)
        self.assertEqual(slots["estadisticas"]["bl_entre_modulos"], 1)
        with self.assertRaises(rel_prelink.RelError):  # en MEM2 los bl no llegan al DOL
            rel_prelink.prelink(make_dol(), self._rels(), 0x93000000, 0x93800000)

    def test_rel_desde_rels_arc_lz(self):
        rels = self._rels()
        arc = u8.build({f"rels/{r.name}.rel": bytes(r.data) for r in rels})
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "rels.arc")
            with open(p, "wb") as fh:
                fh.write(lz.compress_lz10(arc))
            self.assertEqual(sorted(r.name for r in rel_prelink.load_rels(p)), ["d_a_aNP", "d_a_bNP"])

    def test_plan(self):
        plan = ss_inventario.Plan(os.path.join(ROOT, "tools", "ss_hle_plan.json"))
        cases = {("revolution/gx/GXGeometry.c", "GXBegin"): "tuna_gx",
                 ("PowerPC_EABI_Support/MSL/MSL_C/PPC_EABI/mem.c", "memcpy"): "tuna_math",
                 ("d/d_dylink.cpp", "do_link__20DynamicModuleControlFv"): "tuna_rel",
                 ("egg/gfx/eggPostEffectBase.cpp", "draw__Q23EGG14PostEffectBaseFff"): "tuna_post",
                 ("revolution/bte/gki_buffer.c", "GKI_init"): "-",
                 ("d/a/d_a_player.cpp", "execute__9daPlayerFv"): "juego",
                 ("nw4r/g3d/g3d_draw.cpp", "DrawResMdlLoop"): "nw4r/egg"}
        for (path, name), mod in cases.items():
            self.assertEqual(plan.classify(path, name)["modulo"], mod, name)
        self.assertEqual(plan.gx_class("GXCallDisplayList"), "listas de display")
        self.assertEqual(plan.gx_class("GXSetTevOrder"), "estado (registros BP/CP/XF directos)")

    def test_puerto_soup01(self):
        r = random.Random(11)
        sizes = [r.choice((16, 28, 44, 60, 92, 140, 268)) for _ in range(300)]
        bodies = [func_body(r, s) for s in sizes]
        us_text, us_addrs = layout_code(bodies, 0x80006000)
        # disco europeo: una función nueva antes de la 100 y la 200 crece 8 bytes
        pal_bodies = list(bodies)
        pal_bodies[200] = bodies[200][:4] + struct.pack(">2I", code_word(r), code_word(r)) + bodies[200][4:]
        pal_bodies.insert(100, func_body(r, 52))
        pal_text, pal_addrs = layout_code(pal_bodies, 0x80006000)
        pal_addrs = pal_addrs[:100] + pal_addrs[101:]          # sin la nueva
        # RELs: uno idéntico (mismo SHA-1) y otro con la primera función más grande
        rr = random.Random(5)
        t_a, a_offs = layout_code([func_body(rr, 32), func_body(rr, 48)], 0)
        t_b, b_offs = layout_code([func_body(rr, 32), func_body(rr, 64), func_body(rr, 16)], 0)
        rel_a = make_rel(7, t_a, bytes(8), 8, {})
        rel_b_us = make_rel(8, t_b, bytes(8), 8, {})
        t_b_pal, b_pal_offs = layout_code([func_body(rr, 48), t_b[b_offs[1]:b_offs[1] + 64],
                                           t_b[b_offs[2]:b_offs[2] + 16]], 0)
        rel_b_pal = make_rel(8, t_b_pal, bytes(8), 8, {})
        with tempfile.TemporaryDirectory() as tmp:
            cfg = us_config(tmp, list(zip(us_addrs, sizes)), {
                "d_a_aNP": (rel_a, [(o, s) for o, s in zip(a_offs, (32, 48))]),
                "d_a_bNP": (rel_b_us, [(o, s) for o, s in zip(b_offs, (32, 64, 16))])})
            out = os.path.join(tmp, "SOUP01")
            rels = [rel_prelink.Rel("d_a_aNP", rel_a), rel_prelink.Rel("d_a_bNP", rel_b_pal)]
            st = puerto.port(dol_with_text(pal_text), rels, cfg, out)
            self.assertEqual(st["rels_identicos"], 1)
            self.assertEqual(st["rels_portados"], 1)
            got = {}
            for line in read_text(os.path.join(out, "symbols.txt")).splitlines():
                m = re.match(r"fn_(\d+) = \.text:0x([0-9A-F]+); // type:function size:0x([0-9A-F]+)(.*)", line)
                got[int(m[1])] = (int(m[2], 16), int(m[3], 16), m[4])
            wrong = [k for k, (a, _s, _t) in got.items() if a != pal_addrs[k]]
            self.assertEqual(wrong, [])
            self.assertGreaterEqual(len(got), 298)
            self.assertNotIn("puerto:", got[50][2])
            self.assertEqual(got[150][0], us_addrs[150] + 0x40)  # tras la función nueva (52 -> 64 alineada)
            self.assertNotIn("dato", read_text(os.path.join(out, "symbols.txt")))
            b_syms = read_text(os.path.join(out, "rels", "d_a_bNP", "symbols.txt"))
            self.assertIn(f".text:0x{b_pal_offs[1]:08X}", b_syms)
            self.assertTrue(os.path.isfile(os.path.join(out, "rels", "d_a_aNP", "symbols.txt")))
            self.assertIn("Seguras", puerto.report(st, os.path.join(out, "PUERTO.md")))
            # las herramientas aceptan la carpeta portada
            plan = ss_inventario.Plan(os.path.join(ROOT, "tools", "ss_hle_plan.json"))
            spl, _ = ss_inventario.read_splits(os.path.join(out, "splits.txt"))
            self.assertEqual(len(spl), 2)
            self.assertEqual(spl[1][0], pal_addrs[150])
            self.assertEqual(plan.classify(spl[1][2], "GXBegin")["modulo"], "tuna_gx")
            _dol, _slots, maps = rel_prelink.prelink(make_dol(), rels, 0x81800000, 0x82400000, out)
            self.assertEqual(len(maps), 5)

    def test_proyecto_fase1(self):
        def ins(op, rt, ra, imm):
            return struct.pack(">I", op << 26 | rt << 21 | ra << 16 | (imm & 0xFFFF))
        base = 0x80006000
        code = bytearray()
        entry = base
        code += struct.pack(">I", 0x48000000 | 0x40 | 1)          # bl __init_registers (+0x40)
        code += bytes(0x40 - len(code))
        code += ins(15, 2, 0, 0x8057) + ins(24, 2, 2, 0x9E40)       # lis/ori r2
        code += ins(15, 13, 0, 0x8057) + ins(24, 13, 13, 0x6E60)    # lis/ori r13
        code += struct.pack(">I", BLR)
        thunk_base = {}
        for name, op in (("__save_fpr", 54), ("__restore_fpr", 50), ("__save_gpr", 36), ("__restore_gpr", 32)):
            while len(code) % 16:
                code += b"\0\0\0\0"
            thunk_base[name] = base + len(code)
            for k, reg in enumerate(range(14, 32)):
                code += ins(op, reg, 11, -(18 - k) * 8)
            code += struct.pack(">I", BLR)
        dol = bytearray(dol_with_text(bytes(code), base))
        struct.pack_into(">I", dol, 0xE0, entry)
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "SOUP01")
            os.makedirs(cfg)
            with open(os.path.join(cfg, "symbols.txt"), "w") as fh:
                fh.write(f"__start = .init:0x{entry:08X}; // type:function size:0x40\n")
                fh.write(f"__init_registers = .init:0x{base + 0x40:08X}; // type:function size:0x14 puerto:supuesta\n")
                for name, a in thunk_base.items():
                    fh.write(f"{name} = .text:0x{a:08X}; // type:function size:0x4C\n")
            pre = os.path.join(tmp, "pre")
            os.makedirs(pre)
            with open(os.path.join(pre, "main_rels.dol"), "wb") as fh:
                fh.write(dol)
            with open(os.path.join(pre, "MAP_rels.txt"), "w") as fh:
                fh.write("# rels\n81800000 daPlayer_ctor\n")
            ws = os.path.join(tmp, "ws")
            os.makedirs(os.path.join(ws, "translator"))
            info = ss_proyecto.make_project(pre, cfg, ws, "SOUP01", sondeo=True)
            self.assertEqual((info["sda_base"], info["sda2_base"]), ("80576E60", "80579E40"))
            self.assertEqual(info["thunks"]["_save_gpr_"], f"{thunk_base['__save_gpr']:08X}")
            proj = os.path.join(ws, "projects", "skyward-soup01")
            yml = read_text(os.path.join(proj, "recomp.yml"))
            self.assertIn("size: 0x02400000", yml)
            self.assertIn("allow_unsupported_instructions: true", yml)
            self.assertIn(f"- 0x{entry:08X}", yml)
            mp = read_text(os.path.join(proj, "MAP.txt"))
            self.assertIn(f"{thunk_base['__save_gpr']:08x} _save_gpr_14", mp)
            self.assertIn(f"{thunk_base['__restore_fpr'] + 17 * 4:08x} _rest_fpr_31", mp)
            self.assertNotIn(" __save_gpr\n", mp)      # en esa dirección manda el nombre del thunk
            self.assertIn("81800000 daPlayer_ctor", mp)
            self.assertTrue(os.path.isfile(os.path.join(ws, "Assets", "skyward", "SOUP01", "main_rels.dol")))
            # informe: trampas UNDEFINED en el C++ generado
            fdir = os.path.join(tmp, "functions")
            os.makedirs(fdir)
            with open(os.path.join(fdir, "f.cpp"), "w") as fh:
                fh.write('UNDEFINED(0x80006044u, 0x7C0004ACu, "sync | x");\n'
                         'UNDEFINED(0x81800010u, 0x4C000064u, "rfi");\n')
            hle = os.path.join(tmp, "hle.json")
            with open(hle, "w") as fh:
                json.dump({"sustituciones": [{"dir": f"{base + 0x40:08X}", "destino": "nativo",
                                              "modulo": "tuna_os"}]}, fh)
            out = os.path.join(tmp, "inf.md")
            sys.argv = ["x", fdir, "--map", os.path.join(proj, "MAP.txt"), "--hle", hle, "-o", out]
            informe.main()
            md = read_text(out)
            self.assertIn("en **2** funciones", md)
            self.assertIn("plan nativo de Tuna (no se traducen): **1**", md)
            self.assertIn("`daPlayer_ctor`", md)

    def test_proyecto_huecos(self):
        """Una función que el puerto no ubicó (solo se llega por vtable) entra al MAP
        si la anterior acaba comprobada, o si la delata el relleno de ceros."""
        W = lambda *ws: b"".join(struct.pack(">I", w) for w in ws)
        base = 0x80004000
        code = (W(0x38600000, 0x38800000, BLR, 0)               # 80004000 conocida (0xC) + relleno
                + W(0x9421FFF0, 0x7C0802A6, 0x38210010, BLR)    # 80004010 desconocida (vtable)
                + W(0x9421FFF0, 0x38210010, BLR, 0)             # 80004020 otra desconocida (prólogo)
                + W(0x38600002, BLR, 0, 0)                      # 80004030 conocida (dudosa, 0x8)
                + W(0x38600003, BLR, 0, 0)                      # 80004040 hueco tras dudosa: no
                + W(0x38600004, BLR, 0, 0))                     # 80004050 conocida
        img = ss_proyecto.Image(dol_with_text(code, base))
        funcs = [(base, 0xC, "confirmada"), (base + 0x30, 0x8, "dudosa"), (base + 0x50, 0x8, "supuesta")]
        got = ss_proyecto.fill_gaps(img, funcs, {base: "a", base + 0x30: "b", base + 0x50: "c"})
        # 80004040 también: tras la dudosa no se mira el hueco, pero el relleno de ceros la delata
        self.assertEqual(got, [base + 0x10, base + 0x20, base + 0x40])
        # el puerto estiró la primera por encima de las desconocidas (redimensionada):
        # el relleno de ceros tras un final las delata igual
        got = ss_proyecto.fill_gaps(img, [(base, 0x30, "redimensionada")], {base: "a", base + 0x30: "b"})
        self.assertIn(base + 0x30 + 0x10, got)     # 80004040, tras el relleno de la dudosa
        self.assertIn(base + 0x10, got)             # blr + cero + código alineado
        self.assertNotIn(base + 0x20, got)          # sin ceros delante: no se adivina
        code2 = (W(0x38600000, BLR, 0, 0) + W(0x38600001, BLR, 0, 0) + W(0x38600002, BLR, 0, 0))
        img2 = ss_proyecto.Image(dol_with_text(code2, base))
        got = ss_proyecto.fill_gaps(img2, [(base, 0x28, "redimensionada")], {base: "a", base + 0x20: "c"})
        self.assertEqual(got, [base + 0x10])        # la tapada en medio aparece

    def test_proyecto_vtable(self):
        """Un método pegado a otro (sin relleno ni prólogo) aparece por su puntero en
        una vtable; las entradas de la tabla de saltos de un switch no cuentan."""
        W = lambda *ws: b"".join(struct.pack(">I", w) for w in ws)
        base = 0x80006000
        code = (W(0x38600000, 0x38600001, 0x38600002, BLR)          # 00 confirmada
                + W(0x9421FFF0, 0x38600003, 0x38210010, BLR)        # 10 hueco
                + W(0x38600004, BLR, 0x38600005, BLR)               # 20 hueco, 28 método pegado
                + W(0x3C808030, 0x38840010, 0x7C64002E, 0x7C6903A6,  # 30 switch: lis/addi/lwzx/mtctr
                    0x4E800420, 0x38600006, BLR, 0x38600007, BLR, 0, 0, 0))  # 40 bctr, 44/4C casos
        dol = bytearray(dol_with_text(code, base))
        struct.pack_into(">4I", dol, 0x300, base + 0x28, base + 0x8, 0, 0)    # vtable + puntero interior
        struct.pack_into(">2I", dol, 0x310, base + 0x44, base + 0x4C)          # tabla del switch
        img = ss_proyecto.Image(bytes(dol))
        self.assertEqual(ss_proyecto.jump_table_slots(img), {0x80300010, 0x80300014})
        got = ss_proyecto.pointer_starts(img, [(base, 0x10, "confirmada"), (base + 0x30, 0x24, "supuesta")])
        self.assertEqual(got, {base + 0x28})

    def test_xref_gaddr(self):
        """Una variable sin nombre de MKW (MKW_GADDR) se encuentra en Skyward Sword
        por la instrucción que la forma en la función del mismo nombre."""
        def ins(op, rt, ra, imm):
            return struct.pack(">I", op << 26 | rt << 21 | ra << 16 | (imm & 0xFFFF))

        def dol_at(base, entry_code, func_addr, func_code):
            code = bytearray(entry_code)
            code += bytes(func_addr - base - len(code)) + func_code
            d = bytearray(dol_with_text(bytes(code), base))
            struct.pack_into(">I", d, 0xE0, base)
            return bytes(d)

        def entry(base):   # __start: bl __init_registers (+0x10); __init_registers: r2/r13
            return (struct.pack(">I", 0x48000000 | 0x10 | 1) + bytes(12) + ins(15, 2, 0, 0x8040) +
                    ins(24, 2, 2, 0x1000) + ins(15, 13, 0, 0x8040) + ins(24, 13, 13, 0x2000) + struct.pack(">I", BLR))
        get = lambda hi, lo: ins(15, 3, 0, hi) + ins(32, 3, 3, lo) + struct.pack(">I", BLR)  # noqa: E731
        with tempfile.TemporaryDirectory() as tmp:
            mkw = os.path.join(tmp, "mkw.dol")
            ss = os.path.join(tmp, "ss.dol")
            with open(mkw, "wb") as fh:
                fh.write(dol_at(0x80006000, entry(0x80006000), 0x80006100, get(0x8039, 0x0010)))
            with open(ss, "wb") as fh:
                fh.write(dol_at(0x80006000, entry(0x80006000), 0x80006200, get(0x8057, 0x1234)))
            ms, ss_sym = os.path.join(tmp, "mkw.txt"), os.path.join(tmp, "ss.txt")
            with open(ms, "w") as fh:
                fh.write("OSGetFoo = .text:0x80006100; // type:function size:0xC\n"
                         "lbl_80390010 = .bss:0x80390010; // type:object size:0x4\n")
            with open(ss_sym, "w") as fh:
                fh.write("OSGetFoo = .text:0x80006200; // type:function size:0xC\n")
            ws = os.path.join(tmp, "ws")
            os.makedirs(os.path.join(ws, "runtime", "src", "hle", "os"))
            os.makedirs(os.path.join(ws, "runtime", "include", "guest_abi"))
            with open(os.path.join(ws, "runtime", "src", "hle", "os", "os_foo.cpp"), "w") as fh:
                fh.write("uint32_t g = MKW_GADDR(80390010);\n")
            for fn in ("guest_versions.inc", "guest_region.h"):
                with open(os.path.join(ws, "runtime", "include", "guest_abi", fn), "w") as fh:
                    fh.write("// vacío\n")
            out = os.path.join(tmp, "x.json")
            xref_gaddr.main(["--workspace", ws, "--mkw-dol", mkw, "--mkw-symbols", ms, "--mkw-region", "P",
                             "--dol", ss, "--symbols", ss_sym, "--json", out])
            res = json.loads(read_text(out))
            self.assertEqual(res["80390010"]["destino"], "80571234")
            self.assertEqual(res["80390010"]["confianza"], "alta")

    def test_nand_exfat(self):
        with tempfile.TemporaryDirectory() as rt:
            os.makedirs(os.path.join(rt, "include"))
            h = "".join(old + "\n" for old, _n in ss_runtime.NAND_PUB_EDITS)
            with open(os.path.join(rt, "include", "nand_settings.h"), "w") as fh:
                fh.write(h)
            self.assertTrue(ss_runtime.patch_nand_publish(rt).startswith("setting.txt"))
            self.assertEqual(ss_runtime.patch_nand_publish(rt), "ya estaba")
            new = read_text(os.path.join(rt, "include", "nand_settings.h"))
            self.assertIn("TunaNandSettings::PublishNoReplace", new)
            self.assertTrue(os.path.isfile(os.path.join(rt, "include", "tuna_nand_publish.h")))

    def test_cryptopp_lista(self):
        with tempfile.TemporaryDirectory() as rt:
            cp = os.path.join(rt, "third_party", "cryptopp")
            os.makedirs(cp)
            for n in ("3way.cpp", "zinflate.cpp", "sha.h", "test.cpp"):
                open(os.path.join(cp, n), "w").close()
            with open(os.path.join(rt, "CMakeLists.txt"), "w") as fh:
                fh.write('if(NOT MKW_NATIVE_PREBUILT_DIR)\n'
                         '    file(GLOB MKW_CRYPTOPP_SOURCES CONFIGURE_DEPENDS\n'
                         '        "${CMAKE_CURRENT_LIST_DIR}/third_party/cryptopp/*.cpp")\n'
                         '    list(FILTER MKW_CRYPTOPP_SOURCES EXCLUDE REGEX "/(test)\\\\.cpp$")\n'
                         '    add_library(mkw_cryptopp STATIC ${MKW_CRYPTOPP_SOURCES})\nendif()\n')
            self.assertEqual(ss_runtime.patch_cryptopp_list(rt), "lista fija de 3 .cpp (sin GLOB)")
            self.assertEqual(ss_runtime.patch_cryptopp_list(rt), "ya estaba")
            new = read_text(os.path.join(rt, "CMakeLists.txt"))
            self.assertNotIn("file(GLOB MKW_CRYPTOPP_SOURCES", new)
            self.assertIn('"${CMAKE_CURRENT_LIST_DIR}/third_party/cryptopp/zinflate.cpp"', new)
            self.assertNotIn("sha.h", new)
            self.assertIn("list(FILTER MKW_CRYPTOPP_SOURCES", new)

    def test_consola(self):
        import subprocess
        base = os.path.join(os.path.dirname(__file__), "..")
        for sh in ("scripts/compilar_aarch64.sh", "packaging/portmaster/Skyward Sword.sh"):
            r = subprocess.run(["bash", "-n", os.path.join(base, sh)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(base, "packaging/portmaster/tunaskyward/port.json"), encoding="utf-8") as fh:
            port = json.load(fh)
        self.assertEqual(port["items"], ["Skyward Sword.sh", "tunaskyward"])
        launcher = read_text(os.path.join(base, "packaging/portmaster/Skyward Sword.sh"))
        self.assertIn('GAMEDIR="$PORTSDIR/tunaskyward"', launcher)
        self.assertNotIn("tunakart", launcher)

    def test_tuna_gx_alfa(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = os.path.join(tmp, "ws")
            rt = os.path.join(ws, "runtime-skyward-soup01")
            os.makedirs(os.path.join(ws, "tuna_gx", "src"))
            os.makedirs(os.path.join(rt, "cmake"))
            edits = ss_runtime.GX_ALPHA_EDITS + ss_runtime.GX_TEX_EDITS["gl_renderer.cpp"]
            gl = "".join(old for i, (old, _n, _w) in enumerate(edits)
                         if not any(old in n for _o, n, _w2 in edits[:i]))   # las que salen de otro cambio, no
            with open(os.path.join(ws, "tuna_gx", "src", "gl_renderer.cpp"), "w") as fh:
                fh.write(gl)
            for filename, anchors in {**ss_runtime.GX_SHADER_EDITS, **ss_runtime.GX_TEX_EDITS}.items():
                if filename == "gl_renderer.cpp":
                    continue
                with open(os.path.join(ws, "tuna_gx", "src", filename), "w") as fh:
                    fh.write("".join(old for old, _, _ in anchors))
            with open(os.path.join(ws, "tuna_gx", "CMakeLists.txt"), "w") as fh:
                fh.write("# tuna_gx\n")
            with open(os.path.join(rt, "cmake", "TunaGx.cmake"), "w") as fh:
                fh.write('set(TUNA_GX_DIR "${CMAKE_CURRENT_LIST_DIR}/../../tuna_gx" CACHE PATH\n'
                         '    "Biblioteca tuna_gx de Tuna Kart")\n')
            rep = ss_runtime.patch_tuna_gx_alpha(rt, ws)
            self.assertTrue(rep.startswith("copia propia"), rep)
            new = read_text(os.path.join(rt, "tuna_gx", "src", "gl_renderer.cpp"))
            self.assertIn("ss_tex::probe()", new)
            self.assertIn("ss_tex::upload(*img)", new)
            self.assertIn("ssTextures.get(e.image, key, h)", read_text(
                os.path.join(rt, "tuna_gx", "src", "gx_recorder.cpp")))
            self.assertTrue(os.path.isfile(os.path.join(rt,"tuna_gx","src","ss_textures.h")))
            self.assertIn("if (u_alpha_one != 0) c.a = 1.0;", new)
            self.assertIn("(it.copyPixFmt & 7) != 1", new)
            self.assertIn("tuna-skyward: EFB sin alfa (RGB8_Z24)", new)
            self.assertIn("pf %u", new)
            self.assertIn("uniform highp sampler2D s_depth", new)
            self.assertIn("glUniform1i(copyDepthLoc, zcopy ? 1 : 0)", new)
            self.assertNotIn("mode = 11;", new)
            self.assertIn("if (preserveEfbDepth)", new)
            self.assertIn("glCopyTexSubImage2D", new)
            self.assertIn("&& !uid.logicOr8", new)
            self.assertIn("or8 %u ztex %x fog %x", new)
            self.assertIn("dst8 | src8", read_text(os.path.join(rt, "tuna_gx", "src", "gl_shadergen.cpp")))
            self.assertNotIn("dst8 | src8", read_text(os.path.join(ws, "tuna_gx", "src", "gl_shadergen.cpp")))
            self.assertEqual(read_text(os.path.join(ws, "tuna_gx", "src", "gl_renderer.cpp")), gl)  # el de Tuna Kart no se toca
            self.assertIn('"${CMAKE_CURRENT_LIST_DIR}/../tuna_gx" CACHE PATH', read_text(os.path.join(rt, "cmake", "TunaGx.cmake")))
            # con otra forma no se aplica nada
            with open(os.path.join(ws, "tuna_gx", "src", "gl_renderer.cpp"), "w") as fh:
                fh.write("// otro\n")
            otro = os.path.join(ws, "runtime-skyward-otro")
            os.makedirs(os.path.join(otro, "cmake"))
            with open(os.path.join(otro, "cmake", "TunaGx.cmake"), "w") as fh:
                fh.write('set(TUNA_GX_DIR "${CMAKE_CURRENT_LIST_DIR}/../../tuna_gx" CACHE PATH\n    "x")\n')
            self.assertIn("no aplicado", ss_runtime.patch_tuna_gx_alpha(otro, ws))
            self.assertFalse(os.path.exists(os.path.join(otro, "tuna_gx")))

    def test_ss_runtime(self):
        """Copia del runtime con una sustitución movida, una variable movida,
        kFacts de SOUP01, la ventana de 12 MiB y tuna_rel; el C++ de tuna_rel
        compila contra encabezados de imitación."""
        with tempfile.TemporaryDirectory() as tmp:
            ws = os.path.join(tmp, "ws")
            rt = os.path.join(ws, "runtime")
            files = {
                "src/hle/os/os_thread.cpp":
                    "extern \"C\" void OSCreateThread_HLE_801a9e84(CpuContext* ctx) { (void)MKW_GADDR(80390010); }\n"
                    "PPC_NATIVE_OVERRIDE_VOID(801A9E84, OSCreateThread_HLE_801a9e84, (CpuContext* ctx), (ctx));\n"
                    "PPC_NATIVE_OVERRIDE_VOID(801B0000, RareMkwThing_HLE_801b0000, (CpuContext* ctx), (ctx));\n"
                    "PPC_NATIVE_OVERRIDE_VOID(801C0000, SinNombre_HLE_801c0000, (CpuContext* ctx), (ctx));\n",
                "src/system_bridge.cpp":
                    "const uint32_t ctorStart = MKW_GADDR(8088F400);\nconst uint32_t ctorEnd = MKW_GADDR(8088F704);\n",
                "src/memory.cpp":
                    'config.regions.push_back(RegionConfig{\n        .name = "MEM1_KAMEK_OVERLAY",\n'
                    '        .baseAddress = 0x81800000,\n        .sizeBytes = 0x200000,\n    });\n',
                "include/guest_abi/guest_region.h":
                    '    return ntscU.found && ntscJ.found ? Row{{pal, ntscU.address, ntscJ.address}}\n'
                    '                                      : throw "PAL address outside guest_abi/guest_versions.inc";\n'
                    '    {"RMCP01", \'P\', 0x524D4350u, 1u, 0x80399180u, "EUR", "RVL-001(EUR)", "LEH", "PAL", "EU"},\n',
                "include/system_bridge.h": "inline constexpr uint32_t kDefaultEntryAddress = 0x800060A4u;\n",
                "game/runtime_config_values.cpp": '#include "generated/RuntimeConfig.h"\n',
                "src/hle/input/wpad.cpp":
                    "extern \"C\" int32_t WPADProbe_HLE(uint32_t chan, uint32_t typePtr) { return -1; }\n"
                    "PPC_NATIVE_OVERRIDE(801C0990, WPADProbe_HLE, int32_t, (uint32_t chan, uint32_t typePtr), "
                    "(chan, typePtr));\n",
                "src/hle/input/pad.cpp":
                    '#include "tuna_input.h"\nstd::mutex g_padMutex;\n'
                    "// ------------------------------------------------- hilo principal (SDL2) --\n"
                    "void TunaInput_HandleSdlEvent(const SDL_Event& ev) {\n"
                    "    if (ev.type == SDL_CONTROLLERDEVICEADDED) {\n    }\n}\n"
                    "void Poll() {\n    for (int port = 0; port < 4; ++port) {\n"
                    "        g_snapshot[port] = s;\n    }\n}\n",
            }
            for rel, text in files.items():
                os.makedirs(os.path.dirname(os.path.join(rt, rel)), exist_ok=True)
                with open(os.path.join(rt, rel), "w") as fh:
                    fh.write(text)
            os.makedirs(os.path.join(ws, "projects", "skyward-soup01"))
            with open(os.path.join(ws, "projects", "skyward-soup01", "recomp.yml"), "w") as fh:
                fh.write("runtime:\n  native_registration_root: projects/skyward-soup01/native\n"
                         "  native_abi_directories: []\n")
            sym = os.path.join(tmp, "soup01.txt")
            with open(sym, "w") as fh:
                fh.write("__start = .init:0x80004050; // type:function size:0x168\n"
                         "OSCreateThread = .text:0x80350000; // type:function size:0x26C\n"
                         "OSLink = .text:0x80360000; // type:function size:0x10\n"
                         "OSLinkFixed = .text:0x80360010; // type:function size:0x10\n"
                         "OSUnlink = .text:0x80360020; // type:function size:0x10\n"
                         "RareMkwThing = .text:0x80370000; // type:function size:0x10 puerto:dudosa\n"
                         "tryLaunchMovie__4MplsFv = .text:0x80006D60; // type:function size:0x60\n"
                         "forceLaunchMovie__4MplsFv = .text:0x80006DC0; // type:function size:0x48\n"
                         "SCGetLanguage = .text:0x803D6500; // type:function size:0x6C\n"
                         "SCGetMplsMoviePlay = .text:0x803D6E90; // type:function size:0x3C\n"
                         "OSExecl = .text:0x803A7870; // type:function size:0x158 puerto:dudosa\n"
                         "WPADProbe = .text:0x803DB230; // type:function size:0x8C\n"
                         "KPADRead = .text:0x803F1E00; // type:function size:0xC\n"
                         "KPADReadEx = .text:0x803F1E10; // type:function size:0x8\n"
                         "KPADEnableMpls = .text:0x803F2E20; // type:function size:0x28\n"
                         "KPADDisableMpls = .text:0x803F2DF0; // type:function size:0x2C\n"
                         "KPADGetMplsStatus = .text:0x803F2E50; // type:function size:0x4\n"
                         "KPADSetControlMplsCallback = .text:0x803F2E60; // type:function size:0x50\n"
                         "KPADStartMplsCalibration = .text:0x803F2FB0; // type:function size:0x4\n"
                         "KPADWorkMplsCalibration = .text:0x803F2FC0; // type:function size:0x4\n"
                         "KPADStopMplsCalibration = .text:0x803F2FD0; // type:function size:0x4\n"
                         "fn_80053240 = .text:0x800533E0; // type:function size:0x35C\n"
                         "GXPeekZ = .text:0x803BD000; // type:function size:0x20\n")
            mkw = os.path.join(tmp, "mkw.txt")
            with open(mkw, "w") as fh:
                fh.write("OSCreateThread = .text:0x801A9E84; // type:function size:0x26C\n"
                         "WPADProbe = .text:0x801C0990; // type:function size:0x8C\n"
                         "RareMkwThing = .text:0x801B0000; // type:function size:0x10\n"
                         "lbl_80390010 = .bss:0x80390010; // type:object size:0x4\n")
            xref = os.path.join(tmp, "xref.json")
            with open(xref, "w") as fh:
                json.dump({"80390010": {"destino": "80571234", "confianza": "alta"},
                           "ARENA_LO": {"destino": "805A0000", "confianza": "alta"},
                           "__funciones_por_bytes__": {"801C0000": {"destino": "80380000", "mkw": "fn_801C0000",
                                                                    "por": "bytes"}}}, fh)
            slots = os.path.join(tmp, "slots.json")
            with open(slots, "w") as fh:
                json.dump({"ventana": ["81800000", "82400000"], "codigo_hasta": "81F8B810",
                           "datos_hasta": "8210972C", "modulos": [
                               {"nombre": "d_lyt_file_select", "id": 27, "prolog": "81800200", "epilog": "0",
                                "unresolved": "0", "secciones": [
                                    {"indice": 1, "dir": "81800200", "tam": 64, "tipo": "codigo"}]},
                               {"nombre": "d_a_bNP", "id": 9, "prolog": "81800020", "epilog": "81800040",
                                "unresolved": "81800060", "secciones": [
                                    {"indice": 1, "dir": "81800000", "tam": 128, "tipo": "codigo"},
                                    {"indice": 2, "dir": "81F8B820", "tam": 16, "tipo": "datos"},
                                    {"indice": 3, "dir": "82000000", "tam": 32, "tipo": "bss"}]},
                               {"nombre": "d_a_aNP", "id": 3, "prolog": "81800100", "epilog": "0",
                                "unresolved": "0", "secciones": [
                                    {"indice": 1, "dir": "81800100", "tam": 64, "tipo": "codigo"}]}]}, fh)
            args = ["--workspace", ws, "--symbols", sym, "--xref", xref, "--mkw-symbols", mkw,
                    "--slots", slots]
            out = os.path.join(ws, "runtime-skyward-soup01")
            # El fixture mínimo no tiene GX, NAND ni Crypto++. La preparación real
            # debe parar antes de sincronizar y conservar la copia anterior.
            os.makedirs(out)
            with open(os.path.join(out, "prueba"), "w") as fh:
                fh.write("anterior")
            with self.assertRaisesRegex(SystemExit, "Parches pendientes"):
                ss_runtime.main(args + ["--estricto"])
            self.assertEqual(read_text(os.path.join(out, "prueba")), "anterior")
            ss_runtime.main(args)
            thr = read_text(os.path.join(out, "src/hle/os/os_thread.cpp"))
            self.assertIn("PPC_NATIVE_OVERRIDE_VOID(80350000, OSCreateThread_HLE_801a9e84", thr)
            self.assertIn("MKW_GADDR(80571234)", thr)
            self.assertIn("TUNA_SS_OFF_OVERRIDE_VOID(801B0000", thr)     # el símbolo es dudoso: se apaga
            self.assertIn("PPC_NATIVE_OVERRIDE_VOID(80380000, SinNombre_HLE_801c0000", thr)  # par por bytes
            self.assertIn('"SOUP01", \'P\', 0x534F5550u, 1u, 0x805A0000u',
                          read_text(os.path.join(out, "include/guest_abi/guest_region.h")))
            self.assertIn("0x80004050u", read_text(os.path.join(out, "include/system_bridge.h")))
            self.assertIn(": Row{{pal, pal, pal}};", read_text(os.path.join(out, "include/guest_abi/guest_region.h")))
            self.assertIn("0xC00000, // tuna skyward", read_text(os.path.join(out, "src/memory.cpp")))
            self.assertIn("generated-skyward-soup01/RuntimeConfig.h",
                          read_text(os.path.join(out, "game/runtime_config_values.cpp")))
            self.assertIn("constexpr uint32_t ctorStart = 0", read_text(os.path.join(out, "src/system_bridge.cpp")))
            self.assertIn("runtime-skyward-soup01/src",
                          read_text(os.path.join(ws, "projects", "skyward-soup01", "recomp.yml")))
            self.assertFalse(os.path.exists(os.path.join(ws, "runtime-skyward-soup01.nuevo")))
            ss = read_text(os.path.join(out, "src/hle/os/tuna_ss_skyward-soup01.cpp"))
            self.assertIn("PPC_NATIVE_OVERRIDE_VOID(80006D60, TunaSS_MplsTryLaunchMovie_80006d60", ss)
            self.assertIn("PPC_NATIVE_OVERRIDE_VOID(803D6500, TunaSS_Idioma_803d6500", ss)
            self.assertIn("PPC_NATIVE_OVERRIDE_VOID(803D6E90, TunaSS_SCGetMplsMoviePlay_803d6e90", ss)
            self.assertNotIn("803A7870", ss)                                  # OSExecl dudoso: no se toca
            self.assertIn("PPC_NATIVE_OVERRIDE_VOID(803DB230, TunaSS_WPADProbe_803db230", ss)
            self.assertIn("PPC_NATIVE_OVERRIDE_VOID(803F1E10, TunaSS_KPADReadEx_803f1e10", ss)
            self.assertIn("PPC_NATIVE_OVERRIDE_VOID(800533E0, TunaSS_CopyRelsArcToNand_800533e0", ss)
            self.assertIn("PPC_NATIVE_OVERRIDE_VOID(803BD000, TunaSS_GXPeekZ_803bd000", ss)
            self.assertIn("TUNA_SS_OFF_OVERRIDE(803DB230, WPADProbe_HLE",
                          read_text(os.path.join(out, "src/hle/input/wpad.cpp")))   # la heredada se apaga
            pad = read_text(os.path.join(out, "src/hle/input/pad.cpp"))
            self.assertIn("TunaSS_CaptureRawLocked(pad && SDL_GameControllerGetAttached(pad)", pad)
            self.assertEqual(pad.count("SSEventLocked(ev);"), 1)
            self.assertIn("NaturalStep(r, ReadPlayer(ctx->gpr[13])", ss)
            self.assertIn('extern "C" void TunaSS_ReadRaw(TunaSSRaw* out, bool menu)', pad)
            self.assertTrue(os.path.isfile(os.path.join(out, "include/tuna_ss_input.h")))
            self.assertIn("OSExecl sin dirección confirmada", read_text(os.path.join(out, "PORT.md")))
            # el original no se toca
            self.assertIn("801A9E84", read_text(os.path.join(rt, "src/hle/os/os_thread.cpp")))
            # tuna_rel compila (encabezados de imitación)
            import shutil as _sh
            import subprocess
            cxx = _sh.which("clang++") or _sh.which("g++")
            if cxx:
                stub = os.path.join(tmp, "stub")
                os.makedirs(stub)
                with open(os.path.join(stub, "hle_stubs.h"), "w") as fh:
                    fh.write("#pragma once\n#include <cstdint>\n#define PPC_NATIVE_OVERRIDE_VOID(a, n, al, cl) "
                             "[[maybe_unused]] static void native_signature_##a al { n cl; }\n")
                with open(os.path.join(stub, "memory.h"), "w") as fh:
                    fh.write("#pragma once\n#include <cstdint>\n#include <cstddef>\nstruct Memory {\n"
                             " static uint32_t Read32(uint32_t); static void Write32(uint32_t, uint32_t);\n"
                             " static void Write8(uint32_t, uint8_t);\n"
                             " static uint8_t* GetPointer(uint32_t, size_t); };\n")
                with open(os.path.join(stub, "ppc_runtime.h"), "w") as fh:
                    fh.write("#pragma once\n#include <cstdint>\nunion PPC_FPR { double d; };\n"
                             "struct CpuContext { uint32_t gpr[32]; PPC_FPR fpr[32]; };\n"
                             "void InvokeIndirectCpu(uint32_t, CpuContext*);\n"
                             "struct TranslatedFunctionRegistry { static const void* FindByAddressPtr(uint32_t); };\n")
                src = os.path.join(out, "src/hle/os/tuna_rel_skyward-soup01.cpp")
                r = subprocess.run([cxx, "-std=c++20", "-fsyntax-only", "-Wall", "-Werror", "-I", stub, src],
                                   capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                # Ejecutar los enlaces reales contra los tres módulos sintéticos.
                probe = os.path.join(tmp, "probe")
                subprocess.run([cxx, "-std=c++20", "-Wall", "-Werror", "-I", stub,
                                "-I", os.path.dirname(src), os.path.join(ROOT, "tests/selector_host.cpp"),
                                "-o", probe], check=True)
                subprocess.run([probe], check=True, timeout=10)
                ss = os.path.join(out, "src/hle/os/tuna_ss_skyward-soup01.cpp")
                r = subprocess.run([cxx, "-std=c++20", "-fsyntax-only", "-Wall", "-Werror", "-I", stub,
                                    "-I", os.path.join(out, "include"), ss],
                                   capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                inc = read_text(os.path.join(out, "src/hle/os/tuna_rel_skyward-soup01.inc"))
                self.assertIn("kFileSelectId = 27u;", inc)
                self.assertLess(inc.index("// d_a_aNP"), inc.index("// d_a_bNP"))   # ordenados por id


if __name__ == "__main__":
    unittest.main(verbosity=1)
