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
    def test_direct(self):
        rows=list(direct_session())
        self.assertIn('Superan el criterio numérico Índices directos.',analysis.report(rows))
        self.assertIn('3 ciclos comparables',analysis.report(rows))
        self.assertIn('40 segundos',analysis.report(rows))
        self.assertIn('Quedan por medir 1',analysis.report(direct_session(2)))
        self.assertIn('Mantener el control',analysis.report(direct_session(gain=3)))
        for key,change in [('con_fila=106','con_fila=23'),('aciertos=954','aciertos=198'),
                           ('color=2226','color=3006'),('cuadros=106 con_fila','cuadros=34 con_fila'),
                           ('i16_directos=106','i16_directos=1'),('ruta=3','ruta=2'),
                           ('ss-flujo-efb','ignorar'),('modo=5 paso','modo=4 paso'),
                           ('con_fila=100','con_fila=0'),('paso=3','paso=0')]:
            self.assertNotIn('Superan',analysis.report(line.replace(key,change) for line in rows),key)
        self.assertIn('3 ciclos comparables',analysis.report(list(session())+rows))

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

def direct_session(count=3,gain=6):
    for line in session(0):
        yield line.replace('modo=4','modo=5')
    for _ in range(count):
        for step,route in enumerate(analysis.DIRECT):
            n=100+(gain if route else 0)
            yield (f'[ss-presenta] modo=1 ruta=1 vsync=1 segundos=10 nuevas={n} repetidas=0 '
                   'negras=0 espera_ms=200 intervalos=99 p95_ms=103')
            yield (f'[ss-flujo] modo=5 paso={step} ruta={route} cuadros={n} grabados={n} aptos={n} '
                   f'copias={3*n} rotadas=0 i16_directos={n if route else 0} fallos=0 '
                   'render_ms=80 cpu_ms=42 copias_ms=24 cpu_copias_ms=3')
            yield ('[ss-flujo-cola] muestras=%d consultas=0 permisos=0 preparar_ms=29 solape_ms=24 '
                   'listo_ms=5 valla_ms=0.01'%n)
            yield '[ss-flujo-gpu] sondas=4 pendientes=4 terminadas=0 fallos=0'
            yield f'[ss-flujo-efb] cuadros={n} con_fila={n} aciertos={9*n} color={21*n} color_ms=48'
            yield f'[ss-vbo] modo=1 ruta=1 cuadros={n} lotes=440 indices=310000'

class Update(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws=Path(tmp.name)
        self.d=self.ws/'runtime-skyward-soup01'/'tuna_gx'/'src'
        self.d.mkdir(parents=True)
        (self.d/'ss_cs.h').write_text('// CS')
        (self.d/'ss_menu.h').write_bytes(Path(edit.__file__).with_name('ss_menu.h').read_bytes())
        self.sources={}
        for name,changes in edit.EDITS.items():
            original='// Local GXHILO y FRENO\n'+'\n'.join(old for old,new in changes)+'\n'
            if name=='gl_renderer.cpp':
                original+=''.join((old+';\n')*num for old,(_,num) in edit.COUNTS.items())
            self.sources[name]=original.replace('\n','\r\n').encode()
            (self.d/name).write_bytes(self.sources[name])

    def test_sync_unrecognized(self):
        edit.update(self.ws)
        rec=self.d/'gx_recorder.cpp'
        rec.write_bytes(b'// variante local desconocida')
        before={p.name:p.read_bytes() for p in self.d.iterdir()}
        with self.assertRaises(ValueError): edit.update(self.ws,paso5=True)
        self.assertEqual(before,{p.name:p.read_bytes() for p in self.d.iterdir()})

    def test_sync_partial(self):
        sources={name:'\n'.join(old for old,_ in changes) for name,changes in edit.sincronia.EDITS.items()}
        patched=edit.sincronia.patch(sources)
        self.assertEqual(patched,edit.sincronia.patch(patched))
        for name,changes in edit.sincronia.EDITS.items():
            changed=patched.copy()
            old,new=changes[-1]
            changed[name]=changed[name].replace(new,old)
            with self.assertRaises(ValueError): edit.sincronia.patch(changed)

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

    def test_private_header(self):
        for header in ('ss_menu.h','ss_flujo.h'):
            with self.subTest(header):
                path=self.d/header
                old=path.read_bytes() if path.exists() else None
                path.write_bytes(b'// private differences')
                with self.assertRaises(ValueError): edit.update(self.ws)
                self.assertEqual(path.read_bytes(),b'// private differences')
                self.assertEqual(self.sources['gl_renderer.cpp'],(self.d/'gl_renderer.cpp').read_bytes())
                if old is None: path.unlink()
                else: path.write_bytes(old)

    def test_upgrade_in_place(self):
        edit.update(self.ws)
        file=self.d/'gl_renderer.cpp'
        new=file.read_text()
        old=new
        for anchor,extra in edit.EFB_EDITS:
            old=old.replace(extra,anchor)
        self.assertNotEqual(old,new)
        file.write_bytes(old.replace('\n','\r\n').encode())
        edit.update(self.ws)
        self.assertEqual(file.read_text(),new)
        edit.update(self.ws)
        self.assertEqual(len(list(self.ws.glob('respaldo-flujo-*'))),2)

    def test_rollback(self):
        original=edit.os.replace
        def stop(a,b):
            if b.name=='host.cpp': raise OSError('fallo simulado')
            original(a,b)
        with patch.object(edit.os,'replace',stop),self.assertRaises(OSError):
            edit.update(self.ws)
        for name,data in self.sources.items():
            self.assertEqual(data,(self.d/name).read_bytes())


def sync_session(count=3,gain=6):
    import re
    for line in direct_session(count,gain):
        if line.startswith('[ss-flujo]'):
            active='ruta=3 ' in line
            line=re.sub(r'i16_directos=\d+', 'i16_directos=0',line).replace('ruta=3','ruta=6')
        if line.startswith('[ss-flujo-cola]') and active:
            line=line.replace('preparar_ms=29 solape_ms=24','preparar_ms=19 solape_ms=10')
        yield line.replace('modo=5','modo=6')
        if not line.startswith('[ss-flujo-efb]'): continue
        n=100+(gain if active else 0)
        yield (f'[ss-sinc] ruta={6 if active else 0} cuadros={n} intentos={91 if active else 0} '
               f'usados={85 if active else 0} invalidos=0 tarde=28 cmd_KiB={64 if active else 0} '
               f'copia_ms={0.22 if active else 0} previo_ms={11 if active else 0} '
               f'antes_ms={10 if active else 0} cola_ms=0.8 pedido_listo_ms={20 if active else 30} tarde_ms=2')
        yield (f'[ss-sinc-152] muestras={n} fbo_ms=1.2 invalidar_ms=2.4 estado_ms=3.45 '
               'uniformes_ms=0.02 texturas_ms=1.5 dibujo_ms=0.23')


class SyncAnalysis(unittest.TestCase):
    def test_valid(self):
        out=analysis.report(sync_session(),require_sync=True)
        self.assertIn('Superan el criterio numérico Preparación anticipada.',out)
        self.assertIn('3 ciclos comparables',out)
        self.assertIn('40 segundos',out)
        self.assertIn('Mayor tiempo en estado',out)
        self.assertIn('636 muestras',out)
        self.assertIn('80.2%',out)
        self.assertIn('Quedan por medir 1',analysis.report(sync_session(count=2)))
        self.assertIn('Mantener el control',analysis.report(sync_session(gain=3)))
        self.assertIn('Exploratorio',analysis.report(s.replace('espera_ms=200','espera_ms=1000')
                                                    for s in sync_session()))

    def test_invalid(self):
        rows=list(sync_session())
        for key,change in [('usados=85','usados=25'),('usados=85','usados=92'),
                           ('intentos=0 usados=0','intentos=26 usados=25'),
                           ('intentos=91','intentos=190'),('invalidos=0','invalidos=1'),
                           ('cmd_KiB=64','cmd_KiB=1200'),('antes_ms=10','antes_ms=15'),
                           ('antes_ms=10','antes_ms=0'),('ss-sinc-152','ignorar'),
                           ('[ss-sinc] ruta=6','[ss-sinc] ruta=3'),('ss-sinc]','ninguno]'),
                           ('estado_ms=3.45','estado_ms=?'),('con_fila=106','con_fila=69'),
                           ('i16_directos=0','i16_directos=1'),('pedido_listo_ms=20','pedido_listo_ms=30'),
                           ('cola_ms=0.8','cola_ms=40'),('fallos=0','fallos=1'),
                           ('cuadros=106 lotes=440','cuadros=106 lotes=550')]:
            self.assertNotIn('Superan',analysis.report(line.replace(key,change) for line in rows),key)
        self.assertIn('Sin muestras',analysis.report(
            line.split('muestras=')[0]+'muestras=0 fbo_ms=0 invalidar_ms=0 estado_ms=0 uniformes_ms=0 texturas_ms=0 dibujo_ms=0'
            if 'ss-sinc-152' in line else line for line in rows))

    def test_last_run_only(self):
        self.assertIn('Falta [ss-flujo-inicio] modo=6',
                      analysis.report(list(sync_session())+list(direct_session()),require_sync=True))
        self.assertIn('3 ciclos comparables',analysis.report(list(direct_session())+list(sync_session())))
        self.assertNotIn('Superan',analysis.report(list(sync_session())[:-2]))
        self.assertNotIn('Superan',analysis.report(s.replace('modo=6','modo=7') for s in sync_session()))

    def test_weighted(self):
        rows,_=analysis.parse(sync_session(1))
        rows[0]['sinc-152'].update(muestras=1,fbo_ms=2)
        rows[1]['sinc-152'].update(muestras=3,fbo_ms=4)
        out=analysis.summary(rows[:2])
        self.assertEqual(out['fbo_ms'],3.5)
        self.assertAlmostEqual(out['used'],85/206)
        self.assertAlmostEqual(out['antes_ms'],1060/206)


def efb_session(count=3,gain=3,paired=True):
    for line in session(0):
        yield line.replace('modo=4','modo=8')
    yield f'[ss-directo-inicio] api=ARM imagenes=8 prueba=1 par={int(paired)}'
    for _ in range(count):
        for step,route in enumerate(analysis.EFB):
            n=50+(gain if route else 0)
            yield (f'[ss-presenta] modo=1 ruta=1 vsync=1 segundos=5.01 nuevas={n} repetidas=0 '
                   'negras=0 espera_ms=200 intervalos=49 p95_ms=103')
            yield (f'[ss-flujo] modo=8 paso={step} ruta={route} cuadros={n} grabados={n} aptos={n} '
                   f'copias={3*n} rotadas=0 i16_directos=0 fallos=0 render_ms={76 if route else 81} '
                   f'cpu_ms=41 copias_ms={17 if route else 24} cpu_copias_ms=3')
            yield (f'[ss-flujo-cola] muestras={n} consultas=0 permisos=0 preparar_ms=29 solape_ms=24 '
                   'listo_ms=5 valla_ms=0.01')
            yield '[ss-flujo-gpu] sondas=2 pendientes=2 terminadas=0 fallos=0'
            yield f'[ss-flujo-efb] cuadros={n} con_fila={n} aciertos={8*n} color={22*n} color_ms=43'
            yield (f'[ss-directo] ruta={route} cuadros={n} candidatas={3*n} directas={3*n if route else 0} '
                   f'pares={13 if route and paired else 0} frias=0')
            yield f'[ss-vbo] modo=1 ruta=1 cuadros={n} lotes=440 indices=310000'


class DirectEfb(unittest.TestCase):
    def test_live_check(self):
        start=['[ss-fetch-inicio] api=ARM prueba=1','[ss-flujo-inicio] modo=8']
        bare='[ss-directo-inicio] api=ARM imagenes=8 prueba=0 par=0'
        old=analysis.report(start+[bare],require_direct=True)
        self.assertIn('EFB directo desactivado',old)
        self.assertIn('no registró la causa',old)
        self.assertNotIn('validado',analysis.report(start,require_direct=True))
        info='[tuna-gx] [ss-directo61] etapa=destino salidas=1 variante=color x=0 y=0 canal=0 esperado=163 leido=92'
        fail=start+[info,bare+' rev=61 variante=ninguna doble=ninguna']
        bad=analysis.report(list(efb_session())+['== Tuna Skyward 2']+fail,require_direct=True)
        self.assertIn('Omite la prueba larga',bad)
        self.assertIn('esperado=163 leido=92',bad)
        self.assertNotIn('Superan',bad)
        good=bare.replace('prueba=0','prueba=1')+' rev=61 variante=color doble=ninguna'
        out=analysis.report(fail+['== Tuna Skyward 3']+start+[good],require_direct=True)
        self.assertIn('EFB directo validado',out)
        self.assertIn('variante color, par=0',out)
        self.assertIn('Aún no hay muestras',out)
        self.assertNotIn('leido=92',out)
        self.assertNotIn('Superan',out)
        self.assertNotIn('validado',analysis.report(start+[good, bare],require_direct=True))
        current=(s+' rev=61 variante=mascara doble=color' if '[ss-directo-inicio]' in s else s for s in efb_session())
        self.assertIn('Superan el criterio numérico EFB directo.',analysis.report(current,require_direct=True))

    def test_full(self):
        out=analysis.report(efb_session(),require_direct=True)
        self.assertIn('Superan el criterio numérico EFB directo.',out)
        self.assertIn('3 ciclos comparables',out)
        self.assertIn('20 segundos',out)
        self.assertIn('954/954 directas',out)
        self.assertIn('78 parejas',out)
        self.assertIn('Quedan por medir 1',analysis.report(efb_session(2)))
        self.assertIn('Mantener el control',analysis.report(efb_session(gain=2)))
        self.assertIn('Solo se validó una salida',analysis.report(efb_session(paired=False)))
        self.assertIn('Falta [ss-flujo-inicio] modo=8',analysis.report(sync_session(),require_direct=True))
        self.assertNotIn('Superan',analysis.report(list(efb_session())+['== Tuna Skyward']))

    def test_guards(self):
        rows=list(efb_session())
        for old,new in (('[ss-directo-inicio]','[otro]'), ('imagenes=8 prueba=1','imagenes=8 prueba=0'),
                        ('par=1','par=0'),('api=ARM imagenes','api=ninguna imagenes'),
                        ('directas=159','directas=0'),('directas=0','directas=100'),
                        ('directas=159','directas=119'),('directas=159','directas=160'),
                        ('pares=13','pares=80'),('frias=0','frias=60'),('candidatas=159','candidatas=158'),
                        ('ruta=8 cuadros=53 candidatas','ruta=0 cuadros=53 candidatas'),
                        ('ss-directo]','otro]'),('negras=0','negras=1'),('segundos=5.01','segundos=10'),
                        ('i16_directos=0','i16_directos=1'), ('cuadros=53 lotes=440','cuadros=53 lotes=479'),
                        ('fallos=0','fallos=1'),('aciertos=424','aciertos=40'),('con_fila=53','con_fila=12')):
            self.assertNotIn('Superan',analysis.report(s.replace(old,new) for s in rows),old)
        self.assertNotIn('Superan',analysis.report(rows[:-1]))

    def test_adjacent_only(self):
        def vary():
            step=0
            for row in efb_session():
                if row.startswith('[ss-flujo]'): step=int(row.split('paso=')[1][0])
                yield row.replace('lotes=440','lotes=500') if step>=2 else row
        out=analysis.report(vary())
        self.assertIn('0 ciclos comparables',out)
        self.assertIn('6 pares adyacentes',out)
        self.assertNotIn('Superan',out)

    def test_reversible(self):
        mod=edit.efb_directo
        original={name:'// Local\n'+'\n'.join(old for old,_ in seq)
                  for name,seq in mod.EDITS.items()}
        new=mod.patch(original)
        self.assertEqual(original,mod.patch(new,reverse=True))
        for name,seq in mod.EDITS.items():
            old,replacement=seq[-1]
            with self.assertRaises(ValueError):
                mod.patch({**original,name:original[name]+old})
            with self.assertRaises(ValueError):
                mod.patch({**new,name:new[name].replace(replacement,old)},reverse=True)


def output_session(count=3,gain=4):
    yield '== Tuna Skyward'
    yield '[ss-salida-inicio] rev=7 shader=1'
    yield '[ss-fetch-inicio] ext=0 arm=1 api=ARM prueba=1'
    yield '[ss-flujo-inicio] modo=9'
    yield '[ss-directo-inicio] api=ARM imagenes=8 prueba=1 par=1 rev=61 variante=color doble=color'
    yield '[ss-gxhilo-inicio] GX en su propio hilo'
    yield '[ss-freno] el juego espera si el renderer lleva 1 cuadro(s) sin tomar'
    yield '[ss-fila] modo=1 ruta=1'
    for _ in range(count):
        for i,k in enumerate((0,10,8,9,9,8,10,0)):
            e=k in (8,10)
            x=k in (9,10)
            n=50+(gain if k==10 else int(x))
            yield (f'[ss-presenta] modo=1 ruta=1 vsync=1 segundos=5.01 nuevas={n} repetidas=0 '
                   f'negras=0 espera_ms=212 intervalos={n-1} p95_ms=104')
            yield (f'[ss-salida] paso={i} ruta={k} cuadros={n} xfb={n} aptas={n} directas={n if x else 0} '
                   f'guardadas=0 presentar_ms={2*n if x else 5*n} swap_ms=23')
            yield (f'[ss-flujo] modo=9 paso={i} ruta={k} cuadros={n} grabados={n} aptos={n} '
                   f'copias={n*3} rotadas=0 i16_directos=0 fallos=0 render_ms={80 if e else 85} '
                   'cpu_ms=40 copias_ms=17 cpu_copias_ms=1.1')
            yield (f'[ss-flujo-cola] muestras={n} consultas=0 permisos=0 preparar_ms=32 solape_ms=25 '
                   'listo_ms=19 valla_ms=0.02')
            yield '[ss-flujo-gpu] sondas=2 pendientes=2 terminadas=0 fallos=0'
            yield f'[ss-flujo-efb] cuadros={n} con_fila={n} aciertos={8*n} color={22*n} color_ms=43'
            yield f'[ss-directo] ruta={k} cuadros={n} candidatas={3*n} directas={3*n if e else 0} pares=0 frias=0'
            yield f'[ss-vbo] modo=1 ruta=1 cuadros={n} lotes=470 indices=330000'


class Output(unittest.TestCase):
    def test_joint(self):
        out=analysis.report(output_session(),require_output=True)
        self.assertIn('Paso 7 activo',out)
        self.assertIn('40 segundos',out)
        self.assertEqual(out.count('3 ciclos comparables'),3)
        self.assertIn('presentar 2.00 ms',out)
        self.assertIn('presentar 5.00 ms',out)
        self.assertIn('XFB directo 324/324',out)
        self.assertIn('Superan el criterio numérico EFB + XFB.',out)
        self.assertIn('Mantener el control',analysis.report(output_session(gain=1)))
        self.assertNotIn('Superan',analysis.report(output_session(count=2)))
        self.assertNotIn('Superan',analysis.report(list(output_session())[:-1]))
        self.assertIn('Falta [ss-flujo-inicio] modo=9',analysis.report(efb_session(),require_output=True))
        self.assertIn('Aún no hay muestras',analysis.report(output_session(count=0),require_output=True))
        self.assertNotIn('Superan',analysis.report(list(output_session())+list(output_session(count=0))))

    def test_same_eight_windows(self):
        raw=list(output_session())
        for old,new in [('shader=1','shader=0'),('rev=61','rev=60'),('prueba=1 par=1','prueba=0 par=0'),
                        ('[ss-salida]','[otro]'),('cuadros=54 xfb=54','cuadros=54 xfb=53'),
                        ('aptas=51','aptas=0'),('directas=51','directas=0'),('guardadas=0','guardadas=1'),
                        ('directas=54','directas=53'),('directas=162','directas=0'),
                        ('candidatas=153 directas=0','candidatas=153 directas=153'),
                        ('presentar_ms=102','presentar_ms=2000'),('presentar_ms=102','otro=102'),
                        ('swap_ms=23','swap_ms=-1'),('modo=9 paso=7','modo=8 paso=7'),
                        ('paso=4 ruta=9','paso=4 ruta=10'),('cuadros=51 lotes=470','cuadros=51 lotes=520'),
                        ('negras=0','negras=1'),('fallos=0','fallos=1'),('intervalos=53 p95_ms=104','intervalos=53 p95_ms=112')]:
            with self.subTest(old=old,new=new):
                lines=[s.replace(old,new) for s in raw]
                self.assertNotEqual(raw,lines)
                self.assertNotIn('Superan',analysis.report(lines,require_output=True))

    def test_reversible(self):
        mod=edit.salida
        original={name:'// Local\n'+'\n'.join(old for old,_ in seq)
                  for name,seq in mod.EDITS.items()}
        new=mod.patch(original)
        self.assertEqual(original,mod.patch(new,reverse=True))
        for name,seq in mod.EDITS.items():
            old,replacement=seq[-1]
            with self.assertRaises(ValueError):
                mod.patch({**original,name:original[name]+old})
            with self.assertRaises(ValueError):
                mod.patch({**new,name:new[name].replace(replacement,old)},reverse=True)
