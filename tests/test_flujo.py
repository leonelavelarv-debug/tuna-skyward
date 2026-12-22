"""Paso 4 sin datos privados. Casos sintéticos para el análisis y la instalación."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from tools.runtime import actualizar_flujo as edit
from tools import analizar_flujo as analysis


def session(count=3, gain=6):
    yield '== Tuna Skyward'
    yield '[ss-gxhilo-inicio] GX en su propio hilo'
    yield '[ss-freno] el juego espera si el renderer lleva 1 cuadro(s) sin tomar'
    yield '[ss-fetch-inicio] ext=0 arm=1 api=ARM prueba=1'
    yield '[ss-fila] modo=1 ruta=1'
    yield '[ss-flujo-inicio] modo=4'
    for _ in range(count):
        for step,route in enumerate(analysis.SEQ):
            n=100+(gain if route else 0)
            yield (f'[ss-presenta] modo=1 ruta=1 vsync=1 segundos=10 nuevas={n} '
                   'repetidas=0 negras=0 espera_ms=255 intervalos=99 p95_ms=103')
            yield (f'[ss-flujo] modo=4 paso={step} ruta={route} cuadros={n} grabados={n+2} aptos={n} '
                   f'copias={n*3} rotadas={n*3 if route==2 else 0} i16_directos={n if route==3 else 0} '
                   'fallos=0 render_ms=81 cpu_ms=38 copias_ms=22 cpu_copias_ms=2')
            yield (f'[ss-flujo-cola] muestras={n} consultas=22 permisos={15 if route==1 else 0} '
                   'preparar_ms=32 solape_ms=30 listo_ms=12 valla_ms=0.02')
            yield '[ss-flujo-gpu] sondas=4 pendientes=3 terminadas=1 fallos=0'
            yield f'[ss-vbo] modo=1 ruta=1 cuadros={n} lotes=451 indices=308000'


class Analysis(unittest.TestCase):
    def test_balanced(self):
        results=analysis.report(session())
        self.assertIn('Superan el criterio numérico Adelanto, Rotación, Índices directos', results)
        self.assertIn('10.60 FPS nuevos',results)
        self.assertIn('Mantener el control', analysis.report(session(gain=4)))
        self.assertIn('Mantener el control', analysis.report(session(count=2)))

    def test_exclusions(self):
        rows=list(session())
        for k,v in [('fallos=0','fallos=1'),('negras=0','negras=1'),('vsync=1','vsync=0'),
                    ('muestras=106','muestras=98'),('paso=2','paso=4'),('modo=1 ruta=1','modo=0 ruta=0'),
                    ('grabados=108','grabados=145'),('p95_ms=103', 'sin_dato')]:
            self.assertNotIn("Superan",analysis.report(line.replace(k,v) for line in rows),k)
        self.assertIn('Sin comparación',analysis.report(rows+['== Tuna Skyward']))
        self.assertNotIn("Superan",analysis.report(rows[:12]))

    def test_different_load(self):
        def vary():
            for i,line in enumerate(session()):
                if (i-6)%40==4: line=line.replace('indices=308000','indices=123000')
                yield line
        self.assertNotIn('Superan',analysis.report(vary()))

    def test_profile(self):
        for mark,repl in [('prueba=1','prueba=0'),('1 cuadro(s)','2 cuadro(s)')]:
            result=analysis.report(s.replace(mark,repl) for s in session())
            self.assertIn('Falta confirmar',result)
            self.assertNotIn('Superan',result)

    def test_effective(self):
        out=analysis.report(line.replace('permisos=15','permisos=0').replace('i16_directos=106','i16_directos=0')
                            for line in session())
        self.assertIn('No se observó ningún adelanto',out)
        self.assertIn('Superan el criterio numérico Rotación.',out)

class Update(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws=Path(tmp.name)
        self.d=self.ws/'runtime-skyward-soup01'/'tuna_gx'/'src'
        self.d.mkdir(parents=True)
        (self.d/'ss_cs.h').write_text('// CS')
        self.sources={}
        for name,changes in edit.EDITS.items():
            original='// Local GXHILO y FRENO\n'+'\n'.join(old for old,new in changes)+'\n'
            if name=='gl_renderer.cpp':
                original+=''.join((old+';\n')*num for old,(_,num) in edit.COUNTS.items())
            self.sources[name]=original.replace('\n','\r\n').encode()
            (self.d/name).write_bytes(self.sources[name])

    def test_reapply(self):
        edit.update(self.ws)
        edit.update(self.ws)
        backup,=self.ws.glob('respaldo-flujo-*')
        for name,data in self.sources.items():
            self.assertEqual(data,(backup/name).read_bytes())
            self.assertIn(b'// Local GXHILO y FRENO\r\n',(self.d/name).read_bytes())
        self.assertTrue((self.d/'ss_flujo.h').is_file())

    def test_unrecognized(self):
        (self.d/'host.cpp').write_text('// otra integración')
        with self.assertRaises(ValueError): edit.update(self.ws)
        self.assertEqual(self.sources['gl_renderer.cpp'],(self.d/'gl_renderer.cpp').read_bytes())
        self.assertFalse((self.d/'ss_flujo.h').exists())

    def test_rollback(self):
        original=edit.os.replace
        def stop(a,b):
            if b.name=='host.cpp': raise OSError('fallo simulado')
            original(a,b)
        with patch.object(edit.os,'replace',stop),self.assertRaises(OSError):
            edit.update(self.ws)
        for name,data in self.sources.items():
            self.assertEqual(data,(self.d/name).read_bytes())
