"""Pruebas de arranque y del código generado sin discos, consola ni Docker."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import skyward
from tunacook import lz, yaz0
from tools.runtime import ss_runtime

ROOT = Path(__file__).resolve().parents[1]
CXX = shutil.which("g++") or shutil.which("clang++")


class Regresiones(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def preparar_port(self):
        ports = self.tmp / "ports & #1"
        shutil.copytree(ROOT / "packaging/portmaster", ports)
        self.launcher = ports / "Skyward Sword.sh"
        self.game = ports / "tunaskyward"
        self.data = self.game / "data"
        for name in ["sys/boot.bin", "sys/main.dol", "sys/fst.bin", "files/rels.arc"]:
            path = self.data / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(b"SOUP01")
        self.bin = self.game / "tunaskyward"
        self.bin.write_text('#!/bin/bash\necho "$TUNA_FLIP" > ran\nexit 37\n')
        self.bin.chmod(0o755)
        # No tocar sysfs ni el PortMaster real.
        self.launcher.write_text(self.launcher.read_text()
            .replace("/sys/devices/system/cpu", str(self.tmp / "cpu"))
            .replace('if [ -f "$d/control.txt" ]', 'if [ "$d" = "$HOME/.local/share/PortMaster" ]'))
        self.governor = self.tmp / "cpu/cpu0/cpufreq/scaling_governor"
        self.governor.parent.mkdir(parents=True)
        self.governor.write_text("ondemand\n")
        pm = self.tmp / ".local/share/PortMaster"
        pm.mkdir(parents=True)
        (pm / "control.txt").write_text('get_controls() { :; }\npm_finish() { echo done > finished; exit 0; }\n')
        self.env = dict(os.environ, HOME=str(self.tmp), BUILD_DIR=str(self.game), JUEGO="SOUP01")

    def test_portmaster(self):
        self.preparar_port()
        (self.game / "env.txt").write_bytes(b"# opciones\r\nTUNA_FLIP=1\r")
        res = subprocess.run(["bash", self.launcher], env=self.env)
        self.assertEqual(res.returncode, 37)
        self.assertEqual((self.game / "ran").read_text(), "1\n")
        self.assertTrue((self.game / "finished").exists())
        self.assertEqual(self.governor.read_text(), "ondemand\n")
        config = (self.game / "UserData/Config.toml").read_text()
        self.assertIn(f'dvd_root = "{self.data}"', config)

    def test_perfil_portmaster(self):
        self.preparar_port()
        self.env.pop("TUNA_SS_ESPADA", None)
        self.bin.write_text('#!/bin/bash\necho "$TUNA_SS_ESPADA" > perfil\n')
        for profile in ["natural", "botones", "stick"]:
            if profile != "natural":
                (self.game / "env.txt").write_text(f"TUNA_SS_ESPADA={profile}\n")
            subprocess.run(["bash", self.launcher], env=self.env, check=True)
            self.assertEqual((self.game / "perfil").read_text().strip(), profile)

    def test_region_y_datos_incompletos(self):
        self.preparar_port()
        for name, value in [("sys/boot.bin", b"SOUE01"), ("sys/boot.bin", b""), ("files/rels.arc", b"")]:
            with self.subTest(name=name, value=value):
                (self.data / "sys/boot.bin").write_bytes(b"SOUP01")
                (self.data / name).write_bytes(value)
                self.assertEqual(subprocess.run(["bash", self.launcher], env=self.env).returncode, 1)
                self.assertFalse((self.game / "ran").exists())

    def test_arranque_wsl(self):
        self.preparar_port()
        self.bin.rename(self.game / "WiiCompiled")
        conf = self.game / "UserData/Config.toml"
        conf.parent.mkdir()
        conf.write_text('[paths]\ndvd_root = "antes"\n[video]\nvsync = false\n')
        cmd = ["bash", ROOT / "scripts/arrancar.sh", self.data]
        res = subprocess.run(cmd, env=dict(self.env, TIEMPO="1"), capture_output=True, text=True)
        self.assertEqual(res.returncode, 37, res.stderr)
        self.assertIn("código 37", res.stdout)
        self.assertIn('vsync = false', conf.read_text())
        self.assertIn(f'dvd_root = "{self.data}"', conf.read_text())

    def test_dos_discos(self):
        work = self.tmp / "work"
        tool = self.tmp / "extractor"
        tool.write_text('#!/bin/bash\nmkdir -p "$5/files" "$5/sys"\ntouch "$5/sys/main.dol"\n'
                        'printf %s "$3" > "$5/sys/boot.bin"\n')
        tool.chmod(0o755)
        with patch.object(skyward.cook, "cook") as cook:
            for gid in ["SOUP01", "SOUE01"]:
                args = SimpleNamespace(work=work, disc=gid+".iso", dolphin_tool=tool, game_id=None,
                                       output="test.pak", only=None, profile="rg35xxh", jobs=1,
                                       no_stub=True, no_movies=True)
                skyward.cmd_cook(args)
                self.assertEqual(cook.call_args.args[2], gid)
                self.assertFalse(Path(cook.call_args.args[0]).exists())

    def test_comprimidos_incompletos(self):
        for data in [b"\x10\x01\0\0\0", b"\x10\x04\0\0\x80\x10",
                     b"\x11\x10\0\0\x80\0", b"\x11\x10\0\0\x80\x10\0\0"]:
            with self.assertRaisesRegex(ValueError, "truncado"):
                lz.decompress(data)
        payload = b"abcdefghijk"
        encoded = yaz0.compress_store(payload)
        self.assertEqual(yaz0.decompress(encoded), payload)
        for n in range(16, len(encoded)):
            with self.assertRaises(ValueError):
                yaz0.decompress(encoded[:n])
        with self.assertRaises(ValueError):
            yaz0.decompress(encoded[:16] + b"\0\x10\0")

    def test_no_borra_dependencia_local(self):
        target = self.tmp / "third_party/ss"
        target.mkdir(parents=True)
        (target / "local").write_text("conservar")
        scripts = self.tmp / "scripts"
        scripts.mkdir()
        fetch = scripts / "fetch_sources.sh"
        shutil.copy(ROOT / "scripts/fetch_sources.sh", fetch)
        # Deshabilitar git durante esta prueba local.
        (self.tmp / "git").write_text("#!/bin/sh\nexit 2\n")
        (self.tmp / "git").chmod(0o755)
        env = dict(os.environ, PATH=f"{self.tmp}:{os.environ['PATH']}")
        res = subprocess.run(["bash", fetch], env=env, capture_output=True)
        self.assertEqual(res.returncode, 1)
        self.assertEqual((target / "local").read_text(), "conservar")

    @unittest.skipUnless(CXX and sys.platform.startswith("linux"), "se necesita C++20 en Linux")
    def test_runtime_nativo(self):
        (self.tmp / "tuna_ss_input.h").write_text(ss_runtime.ss_input.HEADER)
        (self.tmp / "runtime.inc").write_text(ss_runtime.ss_input.CPP + ss_runtime.RELS_CPP)
        subprocess.run([CXX, "-std=c++20", "-Wall", "-Werror", "-I", self.tmp,
                        ROOT / "tests/runtime_host.cpp", "-o", self.tmp / "test"], check=True)
        subprocess.run([self.tmp / "test"], cwd=self.tmp, check=True, timeout=10)

    @unittest.skipUnless(CXX and sys.platform.startswith("linux"), "se necesita C++20 en Linux")
    def test_cola_sdl(self):
        import re
        code = ss_runtime.ss_input.PAD_CAPTURE + ss_runtime.ss_input.PAD_ACCESSOR
        keys = sorted(set(re.findall(r"SDL_SCANCODE_[A-Z0-9_]+", code)))
        (self.tmp / "keys.inc").write_text("enum SDL_Scancode {" + ", ".join(keys) + "};")
        (self.tmp / "tuna_ss_input.h").write_text(ss_runtime.ss_input.HEADER)
        (self.tmp / "pad.inc").write_text(code)
        subprocess.run([CXX, "-std=c++20", "-Wall", "-Werror", "-I", self.tmp,
                        ROOT / "tests/pad_host.cpp", "-o", self.tmp / "pad"], check=True)
        for mode in ["stick", "botones", "natural"]:
            for debug in ["0", "1"]:
                with self.subTest(mode=mode, debug=debug):
                    env = dict(os.environ, TUNA_DEBUG=debug, TUNA_SS_ESPADA=mode)
                    subprocess.run([self.tmp / "pad"], cwd=self.tmp, env=env, check=True, timeout=10)
