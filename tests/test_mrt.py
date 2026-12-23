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

    def test_flujo(self):
        self.invoke("flujo","enviar",success=False)
        self.bin.write_bytes(self.bin.read_bytes()+b" [ss-flujo-inicio] [ss-flujo] [ss-flujo-cola] [ss-flujo-gpu] [ss-reverb]")
        self.invoke("flujo","enviar",success=False)
        self.assertEqual(self.env.read_bytes(),self.orig)
        self.bin.write_bytes(self.bin.read_bytes()+b" [ss-gxhilo-inicio] [ss-freno]")
        self.invoke("flujo","enviar",success=False)
        self.assertEqual(self.env.read_bytes(),self.orig)
        self.bin.write_bytes(self.bin.read_bytes()+b" [ss-flujo-efb]")
        self.invoke("flujo","enviar")
        backup,=self.card.glob(".flujo-*")
        config=self.env.read_text().splitlines()
        for name,val in (("GXHILO",1),("FRENO",1),("Z2",0),("RES",100),("ESPADA","stick"),
                         ("FLUJO",5),("REVERB",1),("LOTES",0),("PRESENTA",1)):
            prefix="TUNA_SS_"+name+"="
            self.assertEqual([row for row in config if row.startswith(prefix)],[prefix+str(val)])
        self.invoke("flujo","normal")
        self.assertNotIn('TUNA_SS_FLUJO',self.env.read_text())
        self.invoke("flujo","restaurar","KNULLI",backup.name)
        self.assertEqual(self.exe.read_bytes(),b"ss-z2-inicio")
        self.assertEqual(self.env.read_bytes(),self.orig)

    def test_sinc(self):
        old=self.orig+b"TUNA_SS_FLUJO=5\nTUNA_UPLOAD_WORKER=0\nTUNA_SYNC=0\nTUNA_CUT_AT_COPY=0\n"
        self.env.write_bytes(old)
        self.bin.write_bytes(self.bin.read_bytes()+b" [ss-flujo-inicio] [ss-flujo] [ss-flujo-cola] [ss-flujo-gpu]"
                             b" [ss-flujo-efb] [ss-reverb] [ss-gxhilo-inicio] [ss-freno]")
        for label in (b" [ss-sinc]",b" [ss-sinc-152]"):
            self.invoke("sinc","enviar",success=False)
            self.assertEqual(self.env.read_bytes(),old)
            self.bin.write_bytes(self.bin.read_bytes()+label)
        self.invoke("sinc","enviar")
        backup,=self.card.glob(".flujo-*")
        actual=self.env.read_text().splitlines()
        self.assertEqual([s for s in actual if s.startswith("TUNA_SS_FLUJO=")],["TUNA_SS_FLUJO=6"])
        for k in ("GXHILO=1","FRENO=1","RES=100","REVERB=1","ESPADA=stick"):
            self.assertIn("TUNA_SS_"+k,actual)
        for k in ("TUNA_UPLOAD_WORKER=0","TUNA_SYNC=0","TUNA_CUT_AT_COPY=0"):
            self.assertNotIn(k,actual)
        self.invoke("sinc","normal")
        self.assertNotIn("TUNA_SS_FLUJO",self.env.read_text())
        self.invoke("sinc","restaurar","KNULLI",backup.name)
        self.assertEqual(self.exe.read_bytes(),b"ss-z2-inicio")
        self.assertEqual(self.env.read_bytes(),old)

    def test_efb_directo(self):
        initial=self.orig+b"TUNA_SS_FLUJO=6\nTUNA_PROFILE=1\n"
        self.env.write_bytes(initial)
        self.bin.write_bytes(self.bin.read_bytes()+b" [ss-flujo-inicio] [ss-flujo] [ss-flujo-cola] [ss-flujo-gpu]"
                             b" [ss-flujo-efb] [ss-reverb] [ss-gxhilo-inicio] [ss-freno] [ss-sinc] [ss-sinc-152]")
        for marker in (b" [ss-directo-inicio]",b" [ss-directo] ruta=",b" [ss-directo61]",b" rev=61"):
            self.invoke("directo","enviar",success=False)
            self.assertEqual(self.env.read_bytes(),initial)
            self.bin.write_bytes(self.bin.read_bytes()+marker)
        self.invoke("directo","enviar")
        backup,=self.card.glob(".flujo-*")
        lines=self.env.read_text().splitlines()
        self.assertEqual([x for x in lines if x.startswith("TUNA_SS_FLUJO=")],["TUNA_SS_FLUJO=8"])
        self.assertNotIn("TUNA_PROFILE=1",lines)
        for key in ("GXHILO=1","FRENO=1","RES=100","REVERB=1","ESPADA=stick","FETCH=1"):
            self.assertIn("TUNA_SS_"+key,lines)
        self.invoke("directo","normal")
        self.assertNotIn("TUNA_SS_FLUJO",self.env.read_text())
        self.invoke("directo","restaurar","KNULLI",backup.name)
        self.assertEqual(self.exe.read_bytes(),b"ss-z2-inicio")
        self.assertEqual(self.env.read_bytes(),initial)

    def test_salida(self):
        original=self.orig+b"TUNA_SS_FLUJO=8\nTUNA_PROFILE=1\n"
        self.env.write_bytes(original)
        self.bin.write_bytes(self.bin.read_bytes()+b" [ss-flujo-inicio] [ss-flujo] [ss-flujo-cola] [ss-flujo-gpu]"
                             b" [ss-flujo-efb] [ss-reverb] [ss-gxhilo-inicio] [ss-freno]"
                             b" [ss-directo-inicio] [ss-directo] ruta= [ss-directo61] rev=61")
        for marker in (b" [ss-salida-inicio] rev=7",b" [ss-salida] paso="):
            self.invoke("salida","enviar",success=False)
            self.assertEqual(self.env.read_bytes(),original)
            self.bin.write_bytes(self.bin.read_bytes()+marker)
        self.invoke("salida","enviar")
        backup,=self.card.glob(".flujo-*")
        lines=self.env.read_text().splitlines()
        self.assertEqual([x for x in lines if x.startswith("TUNA_SS_FLUJO=")],["TUNA_SS_FLUJO=9"])
        self.assertFalse(any(x.startswith(("TUNA_PROFILE=","TUNA_SS_XFB=")) for x in lines))
        self.assertIn("TUNA_SS_ESPADA=stick",lines)
        self.invoke("salida","normal")
        self.assertNotIn("TUNA_SS_FLUJO",self.env.read_text())
        self.invoke("salida","restaurar","KNULLI",backup.name)
        self.assertEqual(self.exe.read_bytes(),b"ss-z2-inicio")
        self.assertEqual(self.env.read_bytes(),original)

    def test_preparacion(self):
        original=self.orig+b"TUNA_SS_FLUJO=9\nTUNA_PROFILE=1\n"
        self.env.write_bytes(original)
        self.bin.write_bytes(self.bin.read_bytes()+b" [ss-flujo-inicio] [ss-flujo] [ss-flujo-cola] [ss-flujo-gpu]"
                             b" [ss-flujo-efb] [ss-reverb] [ss-gxhilo-inicio] [ss-freno]"
                             b" [ss-directo-inicio] [ss-directo] ruta= [ss-directo61] rev=61")
        for marker in (b" [ss-prepara-inicio] rev=8",b" [ss-prepara] paso="):
            self.invoke("preparacion","enviar",success=False)
            self.assertEqual(self.env.read_bytes(),original)
            self.bin.write_bytes(self.bin.read_bytes()+marker)
        self.invoke("preparacion","enviar")
        backup,=self.card.glob(".flujo-*")
        lines=self.env.read_text().splitlines()
        self.assertEqual([x for x in lines if x.startswith("TUNA_SS_FLUJO=")],["TUNA_SS_FLUJO=10"])
        self.assertFalse(any(x.startswith(("TUNA_PROFILE=","TUNA_SS_XFB=")) for x in lines))
        self.assertIn("TUNA_SS_ESPADA=stick",lines)
        self.invoke("preparacion","normal")
        self.assertNotIn("TUNA_SS_FLUJO",self.env.read_text())
        self.invoke("preparacion","restaurar","KNULLI",backup.name)
        self.assertEqual(self.exe.read_bytes(),b"ss-z2-inicio")
        self.assertEqual(self.env.read_bytes(),original)

    def test_datos(self):
        original=self.orig+b"TUNA_SS_FLUJO=10\nTUNA_PROFILE=1\n"
        self.env.write_bytes(original)
        self.bin.write_bytes(self.bin.read_bytes()+b" [ss-flujo-inicio] [ss-flujo] [ss-flujo-cola] [ss-flujo-gpu]"
                             b" [ss-flujo-efb] [ss-reverb] [ss-gxhilo-inicio] [ss-freno]"
                             b" [ss-directo-inicio] [ss-directo] ruta= [ss-directo61] rev=61")
        for marker in (b" [ss-prepara-inicio] rev=8",b" [ss-prepara] paso=",
                       b" [ss-datos-inicio] rev=9",b" [ss-datos] paso="):
            self.invoke("datos","enviar",success=False)
            self.assertEqual(self.env.read_bytes(),original)
            self.bin.write_bytes(self.bin.read_bytes()+marker)
        self.invoke("datos","enviar")
        backup,=self.card.glob(".flujo-*")
        lines=self.env.read_text().splitlines()
        self.assertEqual([x for x in lines if x.startswith("TUNA_SS_FLUJO=")],["TUNA_SS_FLUJO=11"])
        self.assertFalse(any(x.startswith(("TUNA_PROFILE=","TUNA_SS_XFB=")) for x in lines))
        self.assertIn("TUNA_SS_ESPADA=stick",lines)
        self.invoke("datos","normal")
        self.assertNotIn("TUNA_SS_FLUJO",self.env.read_text())
        self.invoke("datos","restaurar","KNULLI",backup.name)
        self.assertEqual(self.exe.read_bytes(),b"ss-z2-inicio")
        self.assertEqual(self.env.read_bytes(),original)

    def test_cs_installation(self):
        self.invoke("cs","enviar",success=False)
        self.assertEqual(self.env.read_bytes(),self.orig)
        self.bin.write_bytes(self.bin.read_bytes()+b" ss-cs-inicio [ss-cs] [ss-cola]")
        self.env.write_bytes(self.orig+b"TUNA_SS_CS=1\nTUNA_SS_COLA=0\nTUNA_SS_LOTES=2\n")
        old=self.env.read_bytes()
        self.invoke("cs","enviar")
        backup, = self.card.glob(".mrt-*")
        self.assertEqual(self.exe.read_bytes(), self.bin.read_bytes())
        for key,expected in (("CS",2),("COLA",1),("MRT",0),("LOTES",0),("Z2",1),("ESPADA","stick")):
            key="TUNA_SS_"+key+"="
            self.assertEqual([s for s in self.env.read_text().splitlines() if s.startswith(key)], [key+str(expected)])
        self.log.write_text("\n".join(list(cs_cycle())*3))
        self.procenv["TMPDIR"]=str(self.card)
        self.assertIn("Cumple el criterio",self.invoke("cs","medir"))
        self.invoke("cs","normal")
        self.assertIn("TUNA_SS_CS=0",self.env.read_text())
        self.assertIn("TUNA_SS_COLA=0",self.env.read_text())
        self.assertEqual(self.exe.read_bytes(),self.bin.read_bytes())
        self.invoke("cs","restaurar","KNULLI",backup.name)
        self.assertEqual(self.env.read_bytes(),old)
        self.assertEqual(self.exe.read_bytes(),b"ss-z2-inicio")


def cs_cycle(gain=6):
    for step, route in enumerate((0, 1, 1, 0)):
        n=100+route*gain
        yield (f"[ss-presenta] modo=1 ruta=1 vsync=1 segundos=10 nuevas={n} "
               f"intervalos={n-1} p95_ms={130-route*2} negras=0")
        yield (f"[ss-cs] modo=2 ruta={route} paso={step} cuadros={n} aptos={n} "
               f"candidatas={n*3} salidas={route*n*3} envios={route*n*2} frias=0 "
               f"render_ms={76-route*4} cpu_ms=17 copias_ms=15 lotes=482 indices=322000")
        yield (f"[ss-cola] modo=1 muestras={n} pedido_ms=1 preparar_ms=24 solape_ms=18 "
               "listo_ms=1 valla_ms=0.1 fallos=0 anticipados=1")


class Compute(unittest.TestCase):
    def test_ultima_ejecucion(self):
        old = list(cycle()) * 3
        self.assertIn("Sin muestras de CS", report.report(old, cs=True))
        rows = ["[tuna-gx] [ss-cs-inicio] modo=0 prueba=0 cola=1"]
        self.assertIn("modo=0 prueba=0", report.report(rows, cs=True))
        rows += ["== Tuna Skyward", "[tuna-gx] [ss-cs-inicio] modo=2 prueba=1 cola=1"]
        rows += list(cs_cycle()) * 3
        self.assertIn("Cumple el criterio", report.report(rows, cs=True))
        self.assertIn("Sin muestras de CS", report.report(rows + ["== Tuna Skyward"] + old, cs=True))

    def test_comparacion(self):
        rows = list(cs_cycle())
        text = report.report(rows*3)
        self.assertIn("Cumple el criterio", text)
        self.assertIn("1908 destinos con 1272", text)
        self.assertIn("12 pedidos anticipados", text)
        self.assertIn("Mantener el control", report.report(list(cs_cycle(2))*3))
        self.assertIn("Faltan ciclos", report.report(rows*2))
        self.assertIn("Mantener el control", report.report([s.replace("render_ms=72","render_ms=81") for s in rows]*3))

    def test_exclusion(self):
        for old, new in (("muestras=106","muestras=105"),("candidatas=300","candidatas=200"),
                         ("fallos=0","fallos=1"),("indices=322000","indices=0"),
                         ("salidas=318","salidas=0"),("envios=212","envios=10"),
                         ("lotes=482","lotes=950"),("negras=0","negras=1"),
                         ("solape_ms=18","incompleto")):
            rows = list(cs_cycle())
            i = next(i for i,s in enumerate(rows) if old in s)
            rows[i]=rows[i].replace(old,new)
            self.assertIn("0 ciclos",report.report(rows*3),old)
