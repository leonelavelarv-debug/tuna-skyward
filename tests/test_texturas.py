import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

from test_skyward import brres, tex0, plt0
from tunacook import gpu, gxtex as gx, lz, u8

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("cc") and shutil.which("c++"), "requiere compilador en WSL")
class Texturas(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d = Path(temp.name)
        self.data = self.d/"DATA"
        (self.data/"sys").mkdir(parents=True)
        (self.data/"sys/boot.bin").write_bytes(b"SOUP01")
        (self.data/"files").mkdir()
        self.path = self.d/"recursos/texturas.tgx"
        self.stage = self.data/"files/Stage.arc.LZ"

    def test_carga_real(self):
        two = bytearray(tex0(gx.I8,8,4,bytes(range(64))))
        struct.pack_into(">I",two,0x24,2)
        br = brres([("Textures(NW4R)","test",two),
                    ("Textures(NW4R)","ci",tex0(gx.C4,8,8,bytes(range(32)))),
                    ("Palettes(NW4R)","ci",plt0(1,bytes(32)))])
        inside = lz.compress_store(u8.build({"stage.brres":br}))
        archive = lz.compress_store(u8.build({"files/rooms.arc.LZ":inside,"copy.brres":br}))
        self.stage.write_bytes(archive)
        report = gpu.build(self.data,self.path,"exacto")
        self.assertEqual(self.stage.read_bytes(),archive)
        self.assertEqual(report["entradas"],3)
        self.assertEqual(report["duplicadas"],2)
        self.assertEqual(report["avisos"],[])
        self.assertEqual(report["bytes_gpu"],8*4+4*2+8*8*4)
        exe = self.d/"host"
        subprocess.run(["c++","-std=c++20","-Wall","-Werror","-I",ROOT/"tools/runtime",
                        "-I",ROOT/"tunacook",ROOT/"tests/gpu_host.cpp","-o",exe],check=True)
        env = dict(os.environ, TUNA_GAMEDIR=str(self.d),TUNA_SS_TEXTURAS="1")
        env.pop("PETARI_DUMP",None)
        subprocess.run([exe],env=env,check=True)
        subprocess.run([exe,"off"],env=dict(env,TUNA_SS_TEXTURAS="0"),check=True)
        original = self.path.read_bytes()
        for pos in (0, 32, -1):
            damaged = bytearray(original)
            damaged[pos] ^= 0x10
            self.path.write_bytes(damaged)
            subprocess.run([exe,"corrupto"],env=env,check=True)
        self.path.write_bytes(original[:15])
        subprocess.run([exe,"corto"],env=env,check=True)
        self.path.unlink()
        subprocess.run([exe,"ausente"],env=env,check=True)

    def test_color(self):
        # Bloques constantes con y sin transparencia. Solo se comprime el opaco.
        cmpr = b"\xf8\x00\x00\x00"+bytes(4)
        alpha = b"\x00\x00\xf8\x00"+b"\xff"*4
        self.stage.write_bytes(lz.compress_store(brres([
            ("Textures(NW4R)","a",tex0(gx.CMPR,64,64,cmpr*256)),
            ("Textures(NW4R)","b",tex0(gx.CMPR,64,64,alpha*256))])))
        stats = gpu.build(self.data,self.path,"etc2")
        self.assertEqual(stats["bytes_gpu"],2048+16384)
        self.assertEqual(stats["formatos"],{"ETC2_RGB":1,"RGBA8":1})
        self.assertEqual(self.path.read_bytes()[32+2048:32+2048+4],bytes([127,0,0,0]))
        exact = gpu.build(self.data,self.path,"exacto")
        self.assertEqual(exact["bytes_gpu"],32768)

    def test_no_sobrescribir(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b"anterior")
        with self.assertRaises(ValueError):
            gpu.build(self.data,self.path)
        self.assertEqual(self.path.read_bytes(),b"anterior")
        with self.assertRaises(ValueError):
            gpu.build(self.data,self.stage)
