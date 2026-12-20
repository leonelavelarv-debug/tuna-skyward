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

    def test_idioma_simbolos(self):
        sym = self.tmp / "symbols.txt"
        sym.write_text("SCGetLanguage = .text:0x80300000; // type:function size:0x6C puerto:dudosa\n")
        self.assertIsNone(ss_runtime.language_target(sym))
        sym.write_text(sym.read_text()+"getCurrentLanguage__Fv = .text:0x80055000; // type:function size:0x38\n")
        self.assertEqual(ss_runtime.language_target(sym), "getCurrentLanguage__Fv")
        sym.write_text(sym.read_text()+"SCGetLanguage = .text:0x803D1230; // type:function size:0x6C\n")
        self.assertEqual(ss_runtime.language_target(sym), "SCGetLanguage")

    @unittest.skipUnless(CXX, "requiere C++")
    def test_idioma_codigo(self):
        source = self.tmp / "lang.cpp"
        source.write_text("#include <cstdlib>\n#include <cstdio>\n" + ss_runtime.LANG_CPP +
                          "int main() {return TunaSSLanguage();}\n")
        exe = self.tmp / "lang"
        subprocess.run([CXX, "-std=c++20", "-Werror", source, "-o", exe],check=True)
        for opt,code in [(None,4),("es",4),("en",1),("EN",1),("otro",4)]:
            env = dict(os.environ)
            env.pop("TUNA_SS_IDIOMA",None)
            if opt is not None:
                env["TUNA_SS_IDIOMA"]=opt
            proc=subprocess.run([exe],env=env,capture_output=True,text=True)
            self.assertEqual(proc.returncode,code)
            self.assertIn("SC="+str(code),proc.stderr)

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
    def test_resolucion_host(self):
        # Las tres anclas de host.cpp (Tuna Kart 72ba4d8) se cambian una sola vez.
        host = ('#include "gl_shadergen.h"\n'
                + "".join(old + "\n" for old, _ in ss_runtime.RES_EDITS[1:]))
        text, motivo = ss_runtime.patch_res(host)
        self.assertIsNone(motivo)
        self.assertIn('#include "ss_res.h"', text)
        self.assertIn('getenv("TUNA_SS_RES")', text)
        self.assertIn("createTarget(ssRes.w, ssRes.h)", text)
        self.assertIn("if (ss_res::reduced()) glBindSampler(0, 0);", text)
        # Si host.cpp cambia, no se aplica nada a medias.
        otra, motivo = ss_runtime.patch_res(host.replace("sBlitVao", "otroVao"))
        self.assertEqual(otra, host.replace("sBlitVao", "otroVao"))
        self.assertTrue(motivo)
        self.assertEqual(ss_runtime.patch_res(text)[1], "if (scale < 1) scale = 1;")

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
                    for layout in ["", "nintendo", "xbox", "incorrecto"]:
                        env["TUNA_PAD_LAYOUT"] = layout
                        subprocess.run([self.tmp / "pad"], cwd=self.tmp, env=env, check=True, timeout=10)

    def test_layout_lanzador(self):
        self.preparar_port()
        self.bin.write_text('#!/bin/bash\necho "$TUNA_PAD_LAYOUT ${TUNA_PAD_SWAP_AB:-0}" > layout-real\n')
        for mode in ['natural', 'stick', 'botones']:
            for profile in ['nintendo','xbox']:
                for swap in ['0','1']:
                    env = dict(self.env, TUNA_SS_ESPADA=mode, TUNA_PAD_LAYOUT=profile, TUNA_PAD_SWAP_AB=swap)
                    subprocess.run(['bash', self.launcher], env=env, check=True)
                    expected = int((mode == 'natural') != (profile == 'nintendo'))
                    self.assertEqual((self.game/'layout-real').read_text().strip(), f'{profile} {expected}')
        env = dict(self.env,TUNA_SS_ESPADA='natural',TUNA_PAD_LAYOUT='',TUNA_PAD_SWAP_AB='1')
        subprocess.run(['bash', self.launcher], env=env, check=True)
        self.assertEqual((self.game/'layout-real').read_text().strip(),'xbox 1')
        (self.game/'layout.txt').write_bytes(b'Nintendo\r\n')
        subprocess.run(['bash', self.launcher], env=env, check=True)
        self.assertEqual((self.game/'layout-real').read_text().strip(),'nintendo 0')
        (self.game/'env.txt').write_text('TUNA_PAD_LAYOUT=xbox\n')
        subprocess.run(['bash', self.launcher], env=env, check=True)
        self.assertEqual((self.game/'layout-real').read_text().strip(),'xbox 1')

    @unittest.skipUnless(shutil.which("gcc") and sys.platform.startswith("linux"), "se necesita gcc en Linux")
    def test_ayuda_compatibilidad(self):
        self.preparar_port()
        path = self.game/'ayuda-mpls'
        path.mkdir()
        visor=path/'visor'
        subprocess.run(['gcc','-std=c11','-Wall','-Wextra','-Werror',ROOT/'tools/ayuda/visor.c','-ldl','-o',visor],check=True)
        marker='[tuna-ss] Mpls::forceLaunchMovie: el video de MotionPlus no está en el port'
        self.bin.write_text('#!/bin/bash\ntrap "exit 0" TERM\n'
                            f'printf "%s" "{marker[:24]}" >&2\nsleep .1\nprintf "%s\\n" "{marker[24:]}" >&2\n'
                            'while true; do sleep .05; done\n')
        run = lambda: subprocess.run([visor,'--juego',self.bin],capture_output=True,timeout=5)
        got=run()
        self.assertEqual(got.returncode,86,got.stderr)
        self.bin.write_text(f'#!/bin/bash\necho "otro {marker}" >&2\necho "Mpls::tryLaunchMovie" >&2\nexit 37\n')
        self.assertEqual(run().returncode,37)
        self.bin.write_text('#!/bin/bash\nexit 86\n')
        self.assertEqual(run().returncode,86)
        self.bin.write_text('#!/bin/bash\nexit 0\n')
        self.assertEqual(run().returncode,0)

    def test_ayuda_retorno(self):
        self.preparar_port()
        folder = self.game/'ayuda-mpls'
        folder.mkdir()
        visor = folder/'visor'
        visor.write_text('#!/bin/bash\nif [ "$1" = --juego ]; then exec "$2"; fi\necho guia >> acciones\nexit "${GUIA_RC:-0}"\n')
        visor.chmod(0o755)
        self.bin.write_text('#!/bin/bash\nif [ -f acciones ]; then echo titulo >> acciones; exit 0; fi\necho inicio > acciones\nexit 86\n')
        acciones = self.game/'acciones'
        subprocess.run(['bash',self.launcher],env=self.env,timeout=5,check=True)
        self.assertEqual(acciones.read_text().splitlines(),['inicio','guia','titulo'])
        acciones.unlink()
        subprocess.run(['bash',self.launcher],env=dict(self.env,GUIA_RC='130'),timeout=5,check=True)
        self.assertEqual(acciones.read_text().splitlines(),['inicio','guia'])
        acciones.unlink()
        visor.unlink()
        subprocess.run(['bash',self.launcher],env=self.env,timeout=5,check=True)
        self.assertEqual(acciones.read_text().splitlines(),['inicio','titulo'])
        self.bin.write_text('#!/bin/bash\nexit 86\n')
        run = subprocess.run(['bash',self.launcher],env=self.env,timeout=5)
        self.assertEqual(run.returncode,1)

    @unittest.skipUnless(CXX, "se necesita compilador C++")
    def test_salida_manual_mpls(self):
        funcs=ss_runtime.SS_FUNCS
        prefix='#include <cstdio>\n#include <cstdlib>\nint main(){void* ctx=nullptr;\n'
        for func,expected in [('tryLaunchMovie__4MplsFv',0),('forceLaunchMovie__4MplsFv',86)]:
            src=self.tmp/'ayuda.cpp'
            src.write_text(prefix+funcs[func][1]+'\nreturn 0;}\n')
            subprocess.run([CXX,'-std=c++20',src,'-o',self.tmp/'ayuda'],check=True)
            run=subprocess.run([self.tmp/'ayuda'],capture_output=True,timeout=2)
            self.assertEqual(run.returncode,expected)
