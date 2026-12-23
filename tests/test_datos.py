"""Paso 9. Ensayo sintético, sin mediciones de un dispositivo."""
import re
import unittest
from tools import analizar_datos as analysis
from tools.runtime import datos
from test_preparacion import session as earlier


def session(nblocks=3,gain=4):
    for line in earlier(nblocks,gain):
        line=line.replace('modo=10','modo=11').replace('ruta=11','ruta=12')
        if '[ss-prepara-inicio]' in line:
            yield '[ss-datos-inicio] rev=9 worker=1 texturas=1'
        if '[ss-prepara]' in line:
            step=int(re.search('paso=([0-3])',line)[1])
            active=step in (1,2)
            n=50+gain if active else 50
            k=n if active else 0
            route=12 if active else 0
            # La variante separa 128 KiB de proyección y 256 KiB de píxel.
            vs=(128 if active else 384)*1024*n
            fs=(256 if active else 384)*1024*n
            yield (f'[ss-datos] paso={step} ruta={route} cuadros={n} separados={k} cortos={k} cambios=2 errores=0 '
                   f'vertices={n*160000} ids16={k*160000} vs_B={vs} fs_B={fs} '
                   f'estados_ahorro_B={k*384*1024} otros_B={n*4000*1024} estados_ms=1.2 ids_ms=1.1 cpu_preparar_ms=20.1')
            line=re.sub(r'(rapidos|intentos|usados|previo_ms|antes_ms|copia_ms|bp|tex|xf|estados)=[\d.]+',r'\1=0',line)
            if active:
                line=line.replace('subir_ms=14','subir_ms=12').replace('construir_ms=11','construir_ms=13')
        if '[ss-vbo]' in line:
            line+=f' prueba={n} parciales={n} subida_ms=6.1 total_KiB=4700.00 ahorro_KiB=2050.00'
        yield line


class DataTrial(unittest.TestCase):
    def test_mode(self):
        lines=list(session())
        report=analysis.report(lines)
        self.assertIn('6 pares comparables, 3 A-B y 3 B-A',report)
        self.assertIn('696.5 KiB',report)
        self.assertIn('Supera el criterio',report)
        self.assertIn('Mantener el perfil habitual',analysis.report(session(gain=1)))
        self.assertIn('5 pares',analysis.report(lines[:-1]))
        self.assertIn('2 pares',analysis.report(lines+list(session(1))))
        self.assertIn('Falta el modo 11',analysis.report(earlier()))
        self.assertNotIn('Supera el criterio',analysis.report(lines+list(session(1))))

    def test_reject(self):
        lines=list(session())
        for a,b in [('texturas=1','texturas=0'),('worker=1','worker=0'),('modo=11','modo=110'),
                    ('p95_ms=101','p95_ms=125'),('fallos=0','fallos=1'),('errores=0','errores=1'),
                    ('rapidos=0','rapidos=1'),('cortos=54','cortos=59'),
                    ('separados=54','separados=20'),('vertices=8640000','vertices=9450000'),
                    ('ids16=8640000','ids16=8640001'),('estados_ms=1.2','estados_ms=15'),
                    ('cpu_preparar_ms=20.1','cpu_preparar_ms=-2'),('vs_B=7077888','vs_B=3'),
                    ('cuadros=54 lotes=460','cuadros=54 lotes=511'),('paso=1','paso=0'),
                    ('[ss-datos]','[oculto]'),('otros_B=221184000','otros_B=127'),
                    ('estados_ahorro_B=21233664','estados_ahorro_B=0'),
                    ('negras=0','negras=1'),('prueba=54','prueba=48')]:
            with self.subTest(a=a):
                self.assertTrue(any(a in l for l in lines))
                self.assertNotIn('Supera el criterio',analysis.report(l.replace(a,b) for l in lines))
        long=list(session(5))
        i=next(i for i,l in enumerate(long) if '[ss-datos]' in l)
        long[i]=long[i].replace('errores=0','errores=1')
        self.assertNotIn('Supera el criterio',analysis.report(long))

    def test_anchors(self):
        original={f:'\n'.join(a for a,b in items) for f,items in datos.EDITS.items()}
        new=datos.patch(original)
        self.assertEqual(original,datos.patch(new,reverse=True))
        for k,changes in datos.EDITS.items():
            with self.assertRaises(ValueError):
                datos.patch({**original,k:original[k]+changes[0][0]})
            with self.assertRaises(ValueError):
                datos.patch({**new,k:new[k].replace(changes[0][1],'')},reverse=True)


if __name__=='__main__':
    unittest.main()
