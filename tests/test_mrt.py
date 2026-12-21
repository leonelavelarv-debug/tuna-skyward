"""Prueba los perfiles sin abrir una conexión ni utilizar archivos del juego."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tools import analizar_mrt as report

ROOT = Path(__file__).resolve().parents[1]


def cycle(mode="mrt", gain=6, p95=170):
    for step, route in enumerate((0, 1, 1, 0)):
        yield (f"[ss-presenta] modo=1 ruta=1 vsync=1 segundos=10 nuevas={100+route*gain} "
               f"intervalos=99 p95_ms={p95 if route else 176} negras=0")
        yield (f"[ss-{mode}] modo=2 ruta={route} paso={step} cuadros=100 "
               f"aptos=95 patron=95 grupos={route*95} aciertos=0 salidas={route*360} "
               f"pasadas={route*90} respaldo=0 lotes=800 indices=310000")
        yield "[ss-vbo] modo=1 lotes=800 indices=310000"


class Analysis(unittest.TestCase):
    def test_abba(self):
        for mode in ("mrt", "z2"):
            lines = list(cycle(mode))
            self.assertIn("Faltan ciclos", report.report(lines))
            self.assertIn("Cumple", report.report(lines*3))
            self.assertIn("Mantener", report.report(list(cycle(mode, gain=4))*3))
            self.assertIn("Mantener", report.report(list(cycle(mode, p95=180))*3))
            self.assertIn("Faltan ciclos", report.report(lines*3+["== Tuna Skyward"]+lines))

    def test_unmatched(self):
        for a, b in (("negras=0","negras=1"), ("aptos=95","aptos=80"),
                     ("paso=3","paso=2"), ("respaldo=0","respaldo=1"),
                     ("indices=310000","indices=400000"), ("lotes=800","lotes=850"),
                     ("salidas=360","salidas=0")):
            lines = list(cycle())
            index = next(i for i, line in enumerate(lines) if a in line)
            lines[index] = lines[index].replace(a,b)
            self.assertIn("0 ciclos", report.report(lines*3))
        self.assertIn("Sin comparación", report.report([]))
        self.assertIn("0 ciclos", report.report(list(cycle())[:-2]))


class Deployment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        self.card = folder/"card"
        self.ws = folder/"third_party"/"ws"
        self.ws.mkdir(parents=True)
        (self.card/"data/sys").mkdir(parents=True)
        (self.card/"data/sys/boot.bin").write_bytes(b"SOUP01")
        self.env = self.card/"env.txt"
        self.orig = b"# ajustes\r\nTUNA_SS_ESPADA=stick\r\nTUNA_SS_XFB=2\nTUNA_SS_Z2=2\n"
        self.env.write_bytes(self.orig)
        self.exe = self.card/"tunaskyward"
        self.exe.write_bytes(b"ss-z2-inicio")
        self.exe.chmod(0o755)
        self.bin = folder/"build-skyward-aarch64/tunaskyward"
        self.bin.parent.mkdir()
        self.bin.write_bytes(b"ss-z2-inicio ss-mrt-inicio [ss-mrt]")
        self.log = self.card/"launcher.log"
        self.log.write_text("\n".join(list(cycle())*3))
        self.procenv = dict(os.environ, WS=str(self.ws), CARD=str(self.card),
                            PATH=str(folder)+os.pathsep+os.environ["PATH"])
        for cmd, text in {
            "pidof": 'test "${BUSY:-0}" = 1',
            "sync": "exit 0",
            "ssh": r"""
while [ "$1" != root@KNULLI ]; do shift || exit 1; done
shift
[[ "$*" == *"/userdata/roms/ports/tunaskyward"* ]] || exit 1
script="$*"
exec sh -c "${script//\/userdata\/roms\/ports\/tunaskyward/$CARD}"
"""}.items():
            path = folder/cmd
            path.write_text("#!/bin/bash\n" + text + "\n")
            path.chmod(0o755)

    def invoke(self, *args, success=True):
        result = subprocess.run(["bash", str(ROOT/"scripts/mrt_h700.sh"), *args],
                                capture_output=True, text=True, env=self.procenv)
        self.assertEqual(result.returncode == 0, success, result.stdout+result.stderr)
        return result.stdout

    def test_install_and_restore(self):
        self.invoke("enviar")
        self.assertEqual(self.exe.read_bytes(), self.bin.read_bytes())
        config = self.env.read_text().splitlines()
        self.assertIn("TUNA_SS_ESPADA=stick",config)
        self.assertIn("TUNA_SS_XFB=0",config)
        self.assertNotIn("TUNA_SS_XFB=2",config)
        self.assertIn("TUNA_SS_Z2=1",config)
        self.assertIn("TUNA_SS_MRT=2",config)
        backup, = self.card.glob(".mrt-*")
        self.assertEqual((backup/"launcher.log").read_bytes(),self.log.read_bytes())
        self.invoke("restaurar","KNULLI",backup.name)
        self.assertEqual(self.exe.read_bytes(),b"ss-z2-inicio")
        self.assertEqual(self.env.read_bytes(),self.orig)

    def test_profile_without_upload(self):
        self.invoke("z2")
        self.assertIn("TUNA_SS_MRT=0",self.env.read_text())
        self.assertIn("TUNA_SS_Z2=2",self.env.read_text())
        self.assertEqual(self.exe.read_bytes(),b"ss-z2-inicio")
        self.procenv["TMPDIR"] = str(self.card)
        self.assertIn("3 ciclos", self.invoke("medir"))

    def test_guards(self):
        self.invoke("enviar","bad path",success=False)
        self.invoke("restaurar","KNULLI","../etc",success=False)
        self.procenv["BUSY"]="1"
        self.invoke("enviar",success=False)
        self.procenv["BUSY"]="0"
        (self.card/"data/sys/boot.bin").write_bytes(b"SOUE01")
        self.invoke("enviar",success=False)
        self.assertEqual(self.exe.read_bytes(),b"ss-z2-inicio")
        self.assertEqual(self.env.read_bytes(),self.orig)
