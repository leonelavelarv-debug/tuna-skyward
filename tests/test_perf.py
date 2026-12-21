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
            self.assertIn("tuna_gx_sync();  // tuna-skyward", code)
            self.assertIn("== 0x100Cu) tuna_gx_sync();", code)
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
        f, r, rep = ss_perf.reverb_parts({"AXFXReverbStdExpCallback": [0x8012B830]}, {})
        self.assertIn("NextTranslation(0x8012B830u)", f)
        self.assertIn("std::memset(p, 0, 96 * 4);", f)
        self.assertEqual(r, 'REGISTER_NATIVE_WRAPPER_AS(0x8012B830, TunaSS_Reverb_8012b830, "TunaSS_Reverb_8012b830");')
        self.assertEqual(rep, ("AXFXReverbStdExpCallback", "8012B830 (TUNA_SS_REVERB)"))
        self.assertEqual(ss_perf.reverb_parts({}, {})[:2], ("", ""))
        self.assertIn("ya la sustituye", ss_perf.reverb_parts({"AXFXReverbStdExpCallback": [1]}, {1: ["a.cpp"]})[2][1])
        self.assertIn('getenv("TUNA_SS_REVERB")', ss_perf.REVERB_CPP)


if __name__ == "__main__":
    unittest.main()
