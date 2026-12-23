"""Pruebas de integración y comparación del paso 8."""
import unittest
from tools.runtime import preparacion
from tools import analizar_preparacion as analysis


def session(nblocks=3, gain=4):
    yield '== Tuna Skyward'
    yield '[ss-flujo-inicio] modo=10'
    yield '[ss-gxhilo-inicio] GX en su propio hilo'
    yield '[ss-freno] el juego espera si el renderer lleva 1 cuadro(s) sin tomar'
    yield '[ss-fetch-inicio] modo=1 api=ARM prueba=1'
    yield '[ss-fila] modo=1 ruta=1'
    yield '[ss-prepara-inicio] rev=8 worker=1'
    for _ in range(nblocks):
        for step,route in enumerate((0,11,11,0)):
            n=50+(gain if route else 0)
            r=n if route else 0
            build,age,wait,tail=(11,28,200,101) if route else (17,34,400,105)
            yield f'[ss-presenta] modo=1 ruta=1 vsync=1 segundos=5 nuevas={n} repetidas=0 negras=0 espera_ms={wait} intervalos={n-1} p95_ms={tail}'
            yield (f'[ss-prepara] paso={step} ruta={route} cuadros={n} rapidos={r} intentos={r} usados={r} invalidos=0 '
                   f'publicar_ms=0.1 cola_ms=0.2 construir_ms={build} subir_ms=14 entregar_ms=0.1 edad_ms={age} '
                   f'copia_ms={0.4 if r else 0} previo_ms={6 if r else 0} antes_ms={5 if r else 0} '
                   f'presentar_ms=150 swap_ms=25 bp={r*8} tex={r} xf={r*30} estados={r*20}')
            yield (f'[ss-flujo] modo=10 paso={step} ruta={route} cuadros={n} grabados={n} aptos={n} copias={3*n} '
                   'rotadas=0 i16_directos=0 fallos=0 render_ms=80 cpu_ms=40 copias_ms=20 cpu_copias_ms=3')
            yield (f'[ss-flujo-cola] muestras={n} consultas=0 permisos=0 preparar_ms={build+14} '
                   'solape_ms=20 listo_ms=2.6 valla_ms=0.01')
            yield '[ss-flujo-gpu] sondas=2 pendientes=2 terminadas=0 fallos=0'
            yield f'[ss-flujo-efb] cuadros={n} con_fila={n} aciertos={4*n} color={24*n} color_ms=44'
            yield f'[ss-vbo] modo=1 ruta=1 cuadros={n} lotes=460 indices=301000'


class Preparacion(unittest.TestCase):
    def test_pairs(self):
        s=list(session())
        self.assertIn('Supera el criterio',analysis.report(s))
        self.assertIn('6 pares comparables, 3 A-B y 3 B-A',analysis.report(s))
        self.assertIn('Mantener',analysis.report(session(gain=2)))
        self.assertIn('5 pares',analysis.report(s[:-1]))
        self.assertIn('2 pares',analysis.report(s+list(session(1))))
        self.assertIn('Falta el modo 10',analysis.report(s+['== Tuna Skyward']))
        self.assertIn('Falta el modo 10',analysis.report(l.replace('inicio] modo=10','inicio] modo=100') for l in s))
        self.assertNotIn('Supera',analysis.report(s+list(session(1))))
        self.assertNotIn('Supera',analysis.report(l.replace('worker=1','worker=0') for l in s))
        # Fluctuación entre parejas válida, con carga uniforme dentro de cada una.
        altered=[l.replace('lotes=460','lotes=630') if (i-7)%28 in (20,27) else l for i,l in enumerate(s)]
        self.assertIn('6 pares comparables',analysis.report(altered))

    def test_reject(self):
        for a,b in [('p95_ms=101','p95_ms=111'),('cuadros=54 lotes=460','cuadros=54 lotes=510'),
                    ('intervalos=53','intervalos=0'),('color=1296','color=2000'),
                    ('usados=54','usados=62'),('rapidos=54','rapidos=2'),('paso=3','paso=1'),
                    ('invalidos=0','invalidos=1'),('paso=2','paso=0'),('edad_ms=28','edad_ms=31'),
                    ('cola_ms=0.2','cola_ms=-1'),('antes_ms=5','antes_ms=8'),('bp=432','bp=nan'),
                    ('[ss-prepara]','[omitido]'),('permisos=0','permisos=1'),('swap_ms=25','swap_ms=5025'),
                    ('fallos=0','fallos=1'),('negras=0','negras=1'),('xf=1620','xf=-1'),
                    ('grabados=54','grabados=70'),('subir_ms=14','subir_ms=0')]:
            with self.subTest(a=a,b=b):
                sample=list(session())
                self.assertTrue(any(a in l for l in sample))
                self.assertNotIn('Supera',analysis.report(l.replace(a,b) for l in sample))
        s=list(session(5))
        j=next(i for i,l in enumerate(s) if '[ss-flujo-gpu]' in l)
        s[j]=s[j].replace('fallos=0','fallos=1')
        self.assertNotIn('Supera',analysis.report(s))

    def test_anchors(self):
        original={f:'\n'.join(a for a,b in items) for f,items in preparacion.EDITS.items()}
        new=preparacion.patch(original)
        self.assertEqual(original,preparacion.patch(new,reverse=True))
        for k,changes in preparacion.EDITS.items():
            with self.assertRaises(ValueError):
                preparacion.patch({**original,k:original[k]+changes[0][0]})
            with self.assertRaises(ValueError):
                preparacion.patch({**new,k:new[k].replace(changes[0][1],'')},reverse=True)


if __name__=='__main__':
    unittest.main()
