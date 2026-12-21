"""tools/runtime/ss_perf.py: anclas del hilo GX, opciones del traducido, PGO y reverberación."""
import os
import tempfile
import unittest

from tools.runtime import ss_perf


def con_anclas(edits, extra=""):
    return extra + "".join(old + "\n// ...\n" for old, _ in edits)


class Perf(unittest.TestCase):
    def test_pipe_y_encabezado(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "src"))
            os.makedirs(os.path.join(d, "include"))
            with open(os.path.join(d, "src", "pipe.cpp"), "w") as fh:
                fh.write(con_anclas(ss_perf.GXHILO_PIPE_EDITS))
            with open(os.path.join(d, "include", "tuna_gx.h"), "w") as fh:
                fh.write(con_anclas(ss_perf.GXHILO_HEADER_EDITS))
            out, motivo = ss_perf.gxhilo_tuna(d)
            self.assertIsNone(motivo)
            pipe = out["src/pipe.cpp"]
            self.assertIn('#include "ss_gxhilo.h"', pipe)
            self.assertIn("ss_gxhilo::pipe().publish(__PortGXFifoPtr, __PortGXFifoLimit);", pipe)
            self.assertIn("ss_gxhilo::pipe().overflow(", pipe)
            self.assertIn("if (ss_gxhilo::requested()) {", pipe)
            self.assertIn('extern "C" void tuna_gx_frame_boundary(void)', pipe)
            self.assertIn("memcpy(__PortGXFifoPtr, data, k);", pipe)
            self.assertIn("void tuna_gx_sync(void);", out["include/tuna_gx.h"])
            # Un cambio en pipe.cpp deja todo sin tocar.
            with open(os.path.join(d, "src", "pipe.cpp"), "w") as fh:
                fh.write("otra cosa")
            out, motivo = ss_perf.gxhilo_tuna(d)
            self.assertIsNone(out)
            self.assertIn("src/pipe.cpp", motivo)

    def test_runtime_gx_tuna(self):
        copydisp = ("    MKW_GUEST_NEXT(8016FC38)(ctx);\n    if (!sDl.active) {\n"
                    "        VI_HLE_SetXfbReady(xfb);\n")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "src", "hle", "gx_tuna")
            os.makedirs(path)
            f = os.path.join(path, "gx_tuna.cpp")
            with open(f, "w") as fh:
                fh.write(con_anclas(ss_perf.GXHILO_RUNTIME_EDITS, copydisp))
            self.assertTrue(ss_perf.gxhilo_runtime(d).startswith("draw done"))
            code = open(f).read()
            self.assertIn("tuna_gx_sync_from(2);  // tuna-skyward", code)
            self.assertIn("== 0x100Cu) tuna_gx_sync_from(1);", code)
            self.assertIn("tuna_gx_pipe_bytes(data, sizeBytes);", code)
            self.assertLess(code.index("tuna_gx_frame_boundary();"), code.index("VI_HLE_SetXfbReady(xfb);"))
            self.assertEqual(ss_perf.gxhilo_runtime(d), "ya estaba")
            with open(f, "w") as fh:
                fh.write(con_anclas(ss_perf.GXHILO_RUNTIME_EDITS))     # sin GXCopyDisp
            self.assertIn("GXCopyDisp", ss_perf.gxhilo_runtime(d))

    def test_traducido_cmake(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "cmake"))
            f = os.path.join(d, "cmake", "PublicProducts.cmake")
            with open(f, "w") as fh:
                fh.write("function(mkw_apply_translated_compile_options target)\n"
                         "    target_compile_options(${target} PRIVATE\n" + ss_perf.TRADUCIDO_OLD + "    )\nendfunction()\n")
            self.assertEqual(ss_perf.traducido_cmake(d), "MKW_SS_TRADUCIDO_OPCIONES (O3, PGO)")
            code = open(f).read()
            self.assertLess(code.index('set(MKW_SS_TRADUCIDO_OPCIONES ""'), code.index("function("))
            self.assertLess(code.index("-fno-slp-vectorize"), code.index("${MKW_SS_TRADUCIDO_OPCIONES}"))
            self.assertEqual(ss_perf.traducido_cmake(d), "ya estaba")

    def test_pgo_host(self):
        host = con_anclas(ss_perf.PGO_HOST_EDITS)
        text, motivo = ss_perf.pgo_host(host)
        self.assertIsNone(motivo)
        self.assertIn('#include "ss_pgo.h"', text)
        self.assertIn("ss_pgo::start();", text)
        self.assertIn("ss_pgo::tick();", text)
        self.assertEqual(ss_perf.pgo_host("nada")[1], '#include "gl_shadergen.h"')

    def test_reverberacion(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "src", "hle", "audio"))
            f = os.path.join(d, "src", "hle", "audio", "ax_effects.cpp")
            with open(f, "w") as fh:
                fh.write("// antes\n" + ss_perf.REVERB_OLD + "    otro();\n}\n")
            self.assertTrue(ss_perf.reverb_runtime(d).startswith("TUNA_SS_REVERB=0"))
            code = open(f).read()
            self.assertIn('getenv("TUNA_SS_REVERB")', code)
            self.assertLess(code.index("if (!TunaSSReverbOn())"), code.index("otro();"))
            self.assertIn("std::memset(p, 0, 96 * 4);", code)
            self.assertEqual(ss_perf.reverb_runtime(d), "ya estaba")
            with open(f, "w") as fh:
                fh.write("nada")
            self.assertIn("no aplicado", ss_perf.reverb_runtime(d))

    def test_freno(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "src", "hle"))
            f = os.path.join(d, "src", "hle", "vi.cpp")
            with open(f, "w") as fh:
                fh.write("// vi\n" + ss_perf.FRENO_OLD + "        g_vi.hasValidXfb = false;\n    }\n")
            self.assertEqual(ss_perf.freno_vi(d), "TUNA_SS_FRENO en el fin de cuadro")
            code = open(f).read()
            self.assertTrue(code.startswith("#include <cstdio>\n#include <cstdlib>\n"))
            self.assertIn('std::getenv("TUNA_SS_FRENO")', code)
            self.assertLess(code.index("port_tuna_renderer_lag() >= freno"), code.index("g_vi.hasValidXfb = false;"))
            self.assertEqual(ss_perf.freno_vi(d), "ya estaba")
            with open(f, "w") as fh:
                fh.write("nada")
            self.assertIn("no aplicado", ss_perf.freno_vi(d))

    def test_gputiempo(self):
        text, motivo = ss_perf.gputiempo(con_anclas(ss_perf.GPUTIEMPO_EDITS))
        self.assertIsNone(motivo)
        self.assertIn('#include "ss_gputiempo.h"', text)
        self.assertIn("ss_gputiempo::beginFrame();", text)
        self.assertIn("ss_gputiempo::endFrame();", text)
        self.assertEqual(text.count("ss_gputiempo::phase("), 4)
        self.assertEqual(ss_perf.gputiempo("x")[1], '#include "ss_region.h"')

    def test_dlconfia(self):
        text, motivo = ss_perf.dlconfia(con_anclas(ss_perf.DLCONFIA_EDITS))
        self.assertIsNone(motivo)
        self.assertLess(text.index("static unsigned ssDlTrust()"), text.index("struct DlEntry {"))
        self.assertLess(text.index("u64 ssChecked"), text.index("static bool ssDlSame("))
        self.assertIn("ssDlSame(e, data, size, frameNumber) && depsCurrent(e)", text)
        self.assertIn("(frameNumber / ssDlTrust()) | (1ull << 63)", text)
        self.assertIn("e.ssChecked = frameNumber;\n", text)

if __name__ == "__main__":
    unittest.main()
