"""tools/rendimiento.py con registros sintéticos (sin consola)."""
import io
import unittest

from tools import rendimiento as rd


def registro(efb, octavos, render, ventanas=10, res=True):
    lineas = []
    if res:
        lineas.append("[tuna-gx] [ss-res-inicio] efb=%dx%d octavos=%d pixeles=1.0%%" % (efb[0], efb[1], octavos))
    lineas.append("[tuna-gx] host: pantalla 640x480 (completa), EFB %dx%d, vsync sí, volteo no" % efb)
    for i in range(ventanas):
        fps = 0.4 if i == 5 else 1000.0 / render          # una pantalla de carga en medio
        lineas += [
            "[tuna-gx] pantalla 30.0 fps, cuadros del juego grabados %.1f/s, renderizados %.1f/s, "
            "esperas al renderer 20.0/s" % (fps, fps),
            "[tuna-gx] hilo principal por vuelta: update 0.1, render %.1f por cuadro nuevo (máx 200.0), "
            "presentar 0.3, swap 4.0 (máx 9.0) ms" % render,
            "[tuna-gx] juego por cuadro: GX (intérprete + grabación) 6,5 ms; preparación del renderer 9.0 ms por cuadro",
            "[tuna-gx] [ss-render] modo=7 n=120 ms_cuadro color=30.00 z=2.00 xfb=1.00 formato=9.00 or=0.50 "
            "resto=40.00 copias=20/2/1 cambios=4 or_n=1 lotes=48000 programas=1 enlaces_evitados=0 "
            "destino_KiB_ahorrados=0 i16=0 indices_KiB_ahorrados=0",
        ]
    return lineas


class Rendimiento(unittest.TestCase):
    def leer(self, nombre, lineas):
        a = rd.Arranque(nombre)
        a.leer(lineas)
        return a

    def test_resumen_y_carga(self):
        a = self.leer("a", registro((640, 528), 8, 100.0, res=False))
        r = a.resumen(saltar=2, saltar_bloques=0)
        self.assertEqual(a.efb, (640, 528))
        self.assertEqual(r["ventanas"], 7)                 # 10 - 2 iniciales - 1 de carga
        self.assertAlmostEqual(r["render_ms"], 100.0)
        self.assertAlmostEqual(r["gx_ms"], 6.5)            # coma decimal admitida
        self.assertAlmostEqual(r["lotes"], 400.0)
        self.assertIn("es el límite", rd.diagnostico(r))

    def test_fraccion_de_pixeles(self):
        ref = self.leer("100", registro((640, 528), 8, 100.0))
        # 6/8: 56.25 % de los píxeles; si el 80 % del render escala, tarda 0.2 + 0.8 * 0.5625.
        otro = self.leer("75", registro((480, 396), 6, 100.0 * (0.2 + 0.8 * 0.5625)))
        self.assertEqual(otro.octavos, 6)
        salida = io.StringIO()
        res = rd.informe([ref, otro], saltar=0, saltar_bloques=0, salida=salida)
        f = rd.fraccion_pixeles(res[0], res[1], 640 * 528, 480 * 396)
        self.assertAlmostEqual(f, 0.8, places=2)
        self.assertIn("80 % del render depende de los píxeles", salida.getvalue())
        self.assertIn("menos pasadas", salida.getvalue())

    def test_techo_del_juego_y_perfil(self):
        # Render de 60 a 95 ms pero el juego siempre da 10 cuadros/s, sin esperas.
        lineas = []
        for i in range(12):
            render = 60.0 + 3 * i
            lineas += [
                "[tuna-gx] pantalla 30.0 fps, cuadros del juego grabados 10.0/s, renderizados 10.0/s, "
                "esperas al renderer 0.0/s",
                "[tuna-gx] hilo principal por vuelta: update 0.1, render %.1f por cuadro nuevo (máx 99.0), "
                "presentar 0.3, swap 0.3 (máx 1.0) ms" % render,
            ]
            if i % 2:
                lineas.append('[tuna-gx] perfil "juego": 9700 muestras (19400 ms de CPU)')
        r = self.leer("t", lineas).resumen(saltar=0, saltar_bloques=0)
        self.assertAlmostEqual(r["cpu_juego"], 97.0)
        d = rd.diagnostico(r)
        self.assertIn("el hilo del juego también es un techo", d)
        self.assertIn("usa el 97 % de un núcleo", d)

    def test_sin_ventanas(self):
        a = self.leer("vacio", ["nada"])
        self.assertIn("sin ventanas", rd.diagnostico(a.resumen(3, 2)))


if __name__ == "__main__":
    unittest.main()
