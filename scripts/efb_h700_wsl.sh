#!/usr/bin/env bash
# Desde WSL con Tuna Skyward ya preparado en C:\tuna-skyward.
# Sin opciones aplica el parche y compila. --instalar también despliega en KNULLI.
# --solo-parche para aplicar sin compilar. No publica ni modifica env.txt.
set -euo pipefail
case "${1:-}" in
  ""|--solo-parche|--instalar) ;;
  *) echo "Uso: bash $0 [--solo-parche|--instalar]"; exit 2 ;;
esac
cd "${SKYROOT:-/mnt/c/tuna-skyward}"
[ -f scripts/preparar_runtime.sh ] && [ -f scripts/desplegar_knulli.ps1 ] || {
  echo "No encuentro el proyecto Tuna Skyward en $PWD"; exit 1;
}
if [[ ${1:-} == --instalar ]]; then
  command -v powershell.exe >/dev/null && command -v wslpath >/dev/null || {
    echo "Falta la integración de WSL con PowerShell"; exit 1;
  }
fi
patch=$(mktemp)
trap 'rm -f -- "$patch"' EXIT
cat >"$patch" <<'TUNA_PATCH_END'
diff --git a/README.md b/README.md
index 99ac0b4..8a9dbfe 100644
--- a/README.md
+++ b/README.md
@@ -93,6 +93,35 @@ texturas de datos de la Mali. En la consola, camina desde la chimenea
 hacia la mesa y vuelve junto a la pared. Comprueba que se vea el piso
 entre las piedras y que la niebla a distancia se conserve.
 
+### Rendimiento del EFB en H700
+
+Al cambiar entre RGB8 y RGBA6, el shader lee el color anterior y escribe
+en el temporal. Ambos intercambian su función sin duplicar la pantalla.
+El FBO y la textura de profundidad se conservan. Cuando cambia el tamaño
+de una copia, se guardan hasta ocho destinos libres con un máximo total de
+2 MiB de píxeles RGBA8, sin contar los metadatos del controlador. Caducan
+después de 120 cuadros de juego sin uso. El XFB queda fuera de la reserva.
+
+Elige una opción en `tunaskyward/env.txt` y reinicia el juego.
+
+| Opción | Cambios de formato sin copia previa | Reutilizar destinos |
+|---|---|---|
+| `TUNA_SS_EFB=3` (predeterminada) | Sí | Sí |
+| `TUNA_SS_EFB=1` | Sí | No |
+| `TUNA_SS_EFB=2` | No | Sí |
+| `TUNA_SS_EFB=0` | No | No |
+
+Para medir, desactiva `TUNA_DEBUG` y repite el mismo recorrido durante
+un minuto con los modos 0 y 3. Espera a que se compile la escena. En
+`launcher.log`, cada línea `[ss-efb]` resume 120 renderizados. Compara
+la mediana (p50) y el percentil 95 (p95) junto con los cuadros renderizados
+por segundo. El tiempo incluye esperas del controlador durante el dibujo.
+La preparación en otro hilo y la presentación se miden por separado.
+Comprueba también el título, las sombras, el suelo y el cambio de habitación.
+
+En PC, `SS_BENCH=1 bash scripts/test_gles.sh` añade una medición aislada
+de seis cambios de formato a 640 × 528. Solo la prueba usa `glFinish`.
+
 ### Comprobación en la RG35XX H
 
 1. Arranca dos veces con el disco europeo extraído. Verifica que carga la
diff --git a/packaging/portmaster/tunaskyward/env.ejemplo.txt b/packaging/portmaster/tunaskyward/env.ejemplo.txt
index f6e807a..ef64236 100644
--- a/packaging/portmaster/tunaskyward/env.ejemplo.txt
+++ b/packaging/portmaster/tunaskyward/env.ejemplo.txt
@@ -4,6 +4,9 @@
 # Si existe recursos/texturas.tgx se usa automáticamente. Para comparar con GX
 # original, quita el signo # de la siguiente línea y reinicia el port.
 #TUNA_SS_TEXTURAS=0
+# EFB. 3 activa ambas mejoras, 1 solo intercambia el color, 2 solo reutiliza
+# destinos de copia y 0 desactiva ambas. Reinicia para cambiar de modo.
+#TUNA_SS_EFB=3
 # Perfil de PortMaster. También admite stick (corte al soltar) o botones.
 #TUNA_SS_ESPADA=natural
 # Velocidad del puntero en los menús y el teclado del nombre (30 a 150).
diff --git a/scripts/test_gles.sh b/scripts/test_gles.sh
index 2c3684d..c676ced 100755
--- a/scripts/test_gles.sh
+++ b/scripts/test_gles.sh
@@ -12,3 +12,11 @@ grep -q 'dst8 | src8' "$GX/src/gl_shadergen.cpp" || { echo "Falta OR RGB8. Ejecu
 sed -n '/static const char\* kCopyVs =/,/^)";/p; /static const char\* kCopyFs =/,/^)";/p' "$renderer" > "$tmp/shader.inc"
 "${CXX:-c++}" -std=c++20 -I"$tmp" -I"$GX/src" "$ROOT/tests/gles_depth.cpp" "$GX/src/gl_shadergen.cpp" -l:libEGL.so.1 -l:libGLESv2.so.2 -o "$tmp/test"
 TUNA_DEBUG=0 PETARI_GLVIS= EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/test"
+
+# Enlazar únicamente las rutinas de EFB del renderer generado.
+"${CXX:-c++}" -std=c++20 -O1 -DTARGET_PC=1 -DTUNA_KNULLI=1 -ffunction-sections -fdata-sections \
+  -I"$GX/include" -I"$GX/src" "$ROOT/tests/gles_efb.cpp" -Wl,--gc-sections \
+  -l:libEGL.so.1 -l:libGLESv2.so.2 -o "$tmp/efb"
+for mode in 0 1 2 3; do
+    TUNA_SS_EFB="$mode" EGL_PLATFORM="${EGL_PLATFORM:-surfaceless}" "$tmp/efb"
+done
diff --git a/tests/gles_efb.cpp b/tests/gles_efb.cpp
new file mode 100644
index 0000000..4185b5a
--- /dev/null
+++ b/tests/gles_efb.cpp
@@ -0,0 +1,152 @@
+// Compilar con scripts/test_gles.sh. Se incluyen las rutinas generadas para
+// probar las mismas llamadas GLES del port, sin arrancar el juego.
+#include <cassert>
+#include <cstdarg>
+#include "gl_renderer.cpp"
+
+extern "C" void port_log(const char* format, ...) {
+    va_list ap;
+    va_start(ap, format);
+    vfprintf(stderr, format, ap);
+    va_end(ap);
+    fputc('\n', stderr);
+}
+
+using namespace gpu;
+
+static void copies() {
+    Renderer::Impl impl;
+    impl.cur = std::make_unique<Prepared>();
+    // Dos direcciones reutilizadas por el posprocesado en las capturas.
+    const int requests[][3] = {
+        {1,608,340}, {1,272,232}, {2,608,340},
+        {2,304,170}, {2,170,304}, {2,152,85}
+    };
+    GLuint live[3]{};
+    for (int frame = 1; frame <= 5; ++frame) {
+        impl.cur->number = frame;
+        ss_efb::stats.created = ss_efb::stats.reused = 0;
+        for (auto [key,w,h] : requests) {
+            auto& c = impl.copyTex(key, w, h);
+            assert(c.tex && c.tex != live[3-key] && c.w == w && c.h == h);
+            live[key] = c.tex;
+            glBindFramebuffer(GL_FRAMEBUFFER, c.fbo);
+            GLint name = 0;
+            glGetFramebufferAttachmentParameteriv(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
+                                                   GL_FRAMEBUFFER_ATTACHMENT_OBJECT_NAME, &name);
+            assert(GLuint(name) == c.tex && glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE);
+            glBindTexture(GL_TEXTURE_2D, c.tex);
+            GLint x, y;
+            glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_WIDTH, &x);
+            glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_HEIGHT, &y);
+            assert(x == w && y == h && impl.ssPool.bytes <= ss_efb::Pool::limit);
+        }
+    }
+    printf("modo %u, destinos creados %u, reutilizados %u, reserva %u bytes\n",
+           ss_efb::mode(), ss_efb::stats.created, ss_efb::stats.reused, impl.ssPool.bytes);
+    const unsigned expected = (ss_efb::mode() & 2) ? 6 : 0;
+    assert(ss_efb::stats.reused == expected && ss_efb::stats.created == 6 - expected);
+    impl.ssPool.trim(126);
+    assert(!impl.ssPool.bytes && glIsTexture(live[1]) && glIsTexture(live[2]));
+}
+
+static void pixels(int w, int h) {
+    Renderer r;
+    EfbTarget t = r.createTarget(w, h);
+    const GLuint fbo = t.fbo, depth = t.depth;
+    GLuint vao;
+    glGenVertexArrays(1, &vao);
+    std::vector<uint8_t> input(w*h*4), result(input.size());
+    for (size_t i=0; i<input.size(); ++i) input[i] = uint8_t((i*131u) ^ (i>>5) ^ (i>>11));
+    glBindTexture(GL_TEXTURE_2D, t.color);
+    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, input.data());
+    glBindFramebuffer(GL_FRAMEBUFFER, t.fbo);
+    glClearDepthf(0.375f);
+    glClearStencil(73);
+    glClear(GL_DEPTH_BUFFER_BIT | GL_STENCIL_BUFFER_BIT);
+    glEnable(GL_STENCIL_TEST);
+    glStencilFunc(GL_NEVER, 0, 255);
+    for (int pass = 0; pass < 6; ++pass) {
+        const GLuint before = t.color;
+        TunaSSReinterpretEfb(t, vao, pass % 2 == 0);
+        assert(t.fbo == fbo && t.depth == depth && glIsEnabled(GL_STENCIL_TEST));
+        assert(t.color != sTunaSSReinterpretTex && (t.color != before) == bool(ss_efb::mode() & 1));
+        assert(glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE);
+        glBindTexture(GL_TEXTURE_2D, t.color);
+        GLint filter;
+        glGetTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, &filter);
+        assert(filter == GL_LINEAR);
+        glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, result.data());
+        assert(glGetError() == GL_NO_ERROR);
+        for (size_t i=0; i<input.size(); i+=4) {
+            const unsigned rgb = (input[i]<<16) | (input[i+1]<<8) | input[i+2];
+            for (int k=0; k<4; k++) {
+                const unsigned six = (rgb >> (18-6*k)) & 63u;
+                const unsigned expected = pass%2 ? (k==3 ? 255 : input[i+k]) : ((six<<2) | (six>>4));
+                assert(result[i+k] == expected);
+            }
+        }
+        // El pase OR RGB8 reutiliza el temporal para conservar el destino.
+        // Debe poder sobrescribirlo sin tocar el color que queda en pantalla.
+        if (pass % 2) {
+            TunaSSPrepareScratch(t);
+            glBindFramebuffer(GL_FRAMEBUFFER, t.fbo);
+            glActiveTexture(GL_TEXTURE12);
+            glBindTexture(GL_TEXTURE_2D, sTunaSSReinterpretTex);
+            glCopyTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 0, 0, w, h);
+            assert(glGetError() == GL_NO_ERROR);
+        }
+    }
+    // GLES en Mesa admite leer D24S8. Comprobar también el stencil tras los cambios.
+    uint32_t z = 0;
+    glReadPixels(0, 0, 1, 1, GL_DEPTH_STENCIL, GL_UNSIGNED_INT_24_8, &z);
+    assert(glGetError() == GL_NO_ERROR && (z & 255) == 73 && std::abs(int(z>>8)-6291456) <= 1);
+    glDisable(GL_STENCIL_TEST);
+    r.destroyTarget(t);
+}
+
+// Medición opcional de seis cambios de formato. glFinish solo se usa en
+// esta prueba aislada, nunca en el juego.
+static void benchmark() {
+    Renderer r;
+    EfbTarget t = r.createTarget(640,528);
+    glClearColor(.41f,.37f,.66f,1.f);
+    glClear(GL_COLOR_BUFFER_BIT);
+    GLuint vao;
+    glGenVertexArrays(1,&vao);
+    std::vector<double> ms;
+    for (int i=0; i<65; ++i) {
+        const auto start = std::chrono::steady_clock::now();
+        for (int j=0; j<6; ++j) TunaSSReinterpretEfb(t,vao,j%2==0);
+        glFinish();
+        const auto delta = std::chrono::steady_clock::now() - start;
+        if (i>=5) ms.push_back(std::chrono::duration<double,std::milli>(delta).count());
+        assert(glGetError()==GL_NO_ERROR);
+    }
+    std::sort(ms.begin(),ms.end());
+    printf("%s modo %u, seis cambios p50 %.3f p95 %.3f ms\n",
+           glGetString(GL_RENDERER),ss_efb::mode(),ms[29],ms[56]);
+    r.destroyTarget(t);
+}
+
+int main() {
+    EGLDisplay d = eglGetDisplay(EGL_DEFAULT_DISPLAY);
+    assert(eglInitialize(d, nullptr, nullptr));
+    EGLConfig c;
+    EGLint n, attrs[] = {EGL_SURFACE_TYPE,EGL_PBUFFER_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_ES3_BIT,EGL_NONE};
+    assert(eglChooseConfig(d, attrs, &c, 1, &n) && n);
+    EGLint options[] = {EGL_CONTEXT_CLIENT_VERSION,3,EGL_NONE};
+    auto ctx = eglCreateContext(d,c,EGL_NO_CONTEXT,options);
+    assert(eglMakeCurrent(d,EGL_NO_SURFACE,EGL_NO_SURFACE,ctx));
+    sTunaSSReinterpretProg = linkProgram(compileShader(GL_VERTEX_SHADER, kCopyVs),
+                                        compileShader(GL_FRAGMENT_SHADER, kTunaSSReinterpretFs));
+    assert(sTunaSSReinterpretProg);
+    sTunaSSReinterpretTo6 = glGetUniformLocation(sTunaSSReinterpretProg, "u_to6");
+    pixels(640,528);
+    pixels(37,29);
+    assert(ss_efb::stats.swaps == ((ss_efb::mode() & 1) ? 12u : 0u));
+    copies();
+    assert(glGetError() == GL_NO_ERROR);
+    puts("OK EFB color, alfa, Z, stencil y reserva");
+    if (std::getenv("SS_BENCH")) benchmark();
+}
diff --git a/tools/runtime/ss_efb.h b/tools/runtime/ss_efb.h
new file mode 100644
index 0000000..6dee4b1
--- /dev/null
+++ b/tools/runtime/ss_efb.h
@@ -0,0 +1,89 @@
+#pragma once
+// Solo hilo de render. Las dos optimizaciones se pueden medir por separado.
+#include <GLES3/gl32.h>
+#include <algorithm>
+#include <cstdint>
+#include <cstdlib>
+#include "port/port.h"
+
+namespace ss_efb {
+inline unsigned mode() {
+    static const unsigned value = [] {
+        const char* e = std::getenv("TUNA_SS_EFB");
+        return e && *e >= '0' && *e <= '3' && !e[1] ? unsigned(*e - '0') : 3u;
+    }();
+    return value;
+}
+
+struct Stats {
+    unsigned swaps = 0, reused = 0, created = 0, count = 0;
+    static constexpr unsigned window = 120;
+    int64_t elapsed[window]{};
+
+    void finish(int64_t ns, unsigned bytes) {
+        elapsed[count++] = ns;
+        if (count < window) return;
+        std::sort(elapsed, elapsed + window);
+        port_log("[ss-efb] modo=%u n=%u render_ms p50=%.2f p95=%.2f blits_evitados=%u reutilizados=%u nuevos=%u reserva_KiB=%u",
+                 mode(), count, elapsed[59] / 1e6, elapsed[113] / 1e6, swaps, reused, created, bytes / 1024);
+        count = swaps = reused = created = 0;
+    }
+};
+inline Stats stats;
+
+// Solo guarda destinos RGBA8 de copias que han quedado sin dueño al cambiar
+// de tamaño. Nunca toca la tabla de direcciones vivas ni las copias de XFB.
+// Cada destino recuperado se sobrescribe entero antes de volver a leerse.
+struct Pool {
+    struct Slot {
+        GLuint tex = 0, fbo = 0;
+        int w = 0, h = 0;
+        uint64_t frame = 0;
+        uint64_t size() const { return uint64_t(w) * h * 4; }
+    };
+    static constexpr unsigned limit = 2 * 1024 * 1024;
+    Slot slots[8]{};
+    unsigned bytes = 0;
+
+    void drop(Slot& s) {
+        glDeleteFramebuffers(1, &s.fbo);
+        glDeleteTextures(1, &s.tex);
+        bytes -= unsigned(s.size());
+        s = {};
+    }
+    void trim(uint64_t frame) {
+        if (!bytes) return;
+        for (auto& s : slots)
+            if (s.tex && frame > s.frame + 120) drop(s);
+    }
+
+    template<class Copy>
+    void resize(Copy& c, int w, int h, uint64_t frame) {
+        Slot old{c.tex, c.fbo, c.w, c.h, frame};
+        c = {};
+        if (mode() & 2) {
+            for (auto& s : slots) {
+                if (!s.tex || s.w != w || s.h != h) continue;
+                c.tex = s.tex;
+                c.fbo = s.fbo;
+                c.w = w;
+                c.h = h;
+                bytes -= unsigned(s.size());
+                s = {};
+                ++stats.reused;
+                break;
+            }
+            if (old.size() <= limit - bytes) {
+                for (auto& s : slots) {
+                    if (s.tex) continue;
+                    s = old;
+                    bytes += unsigned(old.size());
+                    return;
+                }
+            }
+        }
+        glDeleteFramebuffers(1, &old.fbo);
+        glDeleteTextures(1, &old.tex);
+    }
+};
+} // namespace ss_efb
diff --git a/tools/runtime/ss_runtime.py b/tools/runtime/ss_runtime.py
index 5d24190..eb53eb8 100644
--- a/tools/runtime/ss_runtime.py
+++ b/tools/runtime/ss_runtime.py
@@ -300,6 +300,36 @@ def patch_gx_mem2(dst_rt):
 # EFB en 336,224). El arreglo va en una copia propia de tuna_gx dentro del runtime
 # del juego: el tuna_gx de Tuna Kart no se toca.
 GX_ALPHA_EDITS = (
+    ("    std::unordered_map<u64, CopyTex> copies;",
+     "    ss_efb::Pool ssPool;\n    std::unordered_map<u64, CopyTex> copies;", "reserva de copias"),
+    ("""        glDeleteTextures(1, &c.tex);
+        glDeleteFramebuffers(1, &c.fbo);
+        c.tex = c.fbo = 0;
+    }
+    if (!c.tex) {
+        glGenTextures(1, &c.tex);""",
+     """        if (key != kXfbCopyKey) {
+            ssPool.resize(c, w, h, cur->number);
+        } else {
+            glDeleteTextures(1, &c.tex);
+            glDeleteFramebuffers(1, &c.fbo);
+            c = {};
+        }
+    }
+    if (!c.tex) {
+        ++ss_efb::stats.created;
+        glGenTextures(1, &c.tex);""", "reutilizar destinos de igual tamaño"),
+    ("void Renderer::Impl::evictCopies() {",
+     "void Renderer::Impl::evictCopies() {\n    ssPool.trim(cur->number);", "caducar reserva"),
+    ("    const std::vector<Item>& items = cur->items;",
+     "    const auto ssStart = port_host_time_ns();\n    const std::vector<Item>& items = cur->items;", "inicio del render"),
+    ("""        glInvalidateFramebuffer(GL_FRAMEBUFFER, 2, depthOnly);
+    }
+}""",
+     """        glInvalidateFramebuffer(GL_FRAMEBUFFER, 2, depthOnly);
+    }
+    ss_efb::stats.finish(port_host_time_ns() - ssStart, ssPool.bytes);
+}""", "medición del render"),
     ("static const char* kCopyFs = R\"(#version 320 es\n",
      "static GLint sTunaSSAlphaOneLoc = -1;  // tuna-skyward: EFB sin alfa\n"
      "static const char* kCopyFs = R\"(#version 320 es\n", "declaración"),
@@ -421,7 +451,7 @@ GX_ALPHA_EDITS = (
      "    }\n", "programa de reinterpretación"),
     ("void Renderer::Impl::dumpTarget(GLuint fbo, int w, int h, const char* name, bool flip) {\n",
      "// tuna-skyward: el EFB cambia de RGB8_Z24 a RGBA6_Z24 (o al revés): los mismos 24 bits\n"
-     "// se leen de otra forma. Se copia el color y se reescribe con el shader de arriba.\n"
+     "// se leen de otra forma. El shader de arriba lee el color anterior y escribe el nuevo.\n"
      "static void TunaSSPrepareScratch(EfbTarget& t) {\n"
      "    glActiveTexture(GL_TEXTURE0);\n"
      "    if (sTunaSSReinterpretW != t.width || sTunaSSReinterpretH != t.height) {\n"
@@ -432,11 +462,15 @@ GX_ALPHA_EDITS = (
      "        glGenTextures(1, &sTunaSSReinterpretTex);\n"
      "        glBindTexture(GL_TEXTURE_2D, sTunaSSReinterpretTex);\n"
      "        glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, t.width, t.height);\n"
-     "        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);\n"
-     "        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);\n"
-     "        glGenFramebuffers(1, &sTunaSSReinterpretFbo);\n"
-     "        glBindFramebuffer(GL_FRAMEBUFFER, sTunaSSReinterpretFbo);\n"
-     "        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, sTunaSSReinterpretTex, 0);\n"
+     """        // Igual que createTarget: los efectos a media escala filtran el color.
+        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
+        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
+        if (!(ss_efb::mode() & 1)) {
+            glGenFramebuffers(1, &sTunaSSReinterpretFbo);
+            glBindFramebuffer(GL_FRAMEBUFFER, sTunaSSReinterpretFbo);
+            glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, sTunaSSReinterpretTex, 0);
+        }
+"""
      "        sTunaSSReinterpretW = t.width;\n"
      "        sTunaSSReinterpretH = t.height;\n"
      "    }\n"
@@ -445,10 +479,22 @@ GX_ALPHA_EDITS = (
      "    if (!sTunaSSReinterpretProg) return;\n"
      "    TunaSSPrepareScratch(t);\n"
      "    glDisable(GL_SCISSOR_TEST);\n"
-     "    glBindFramebuffer(GL_READ_FRAMEBUFFER, t.fbo);\n"
-     "    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, sTunaSSReinterpretFbo);\n"
-     "    glBlitFramebuffer(0, 0, t.width, t.height, 0, 0, t.width, t.height, GL_COLOR_BUFFER_BIT, GL_NEAREST);\n"
-     "    glBindFramebuffer(GL_FRAMEBUFFER, t.fbo);\n"
+     """    if (ss_efb::mode() & 1) {
+        // El nombre del FBO identifica el EFB entre cuadros. Solo cambia el color,
+        // sin tocar profundidad ni stencil. El shader cubre todo el nuevo destino.
+        glBindFramebuffer(GL_FRAMEBUFFER, t.fbo);
+        std::swap(t.color, sTunaSSReinterpretTex);
+        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, t.color, 0);
+        const GLenum attachment = GL_COLOR_ATTACHMENT0;
+        glInvalidateFramebuffer(GL_FRAMEBUFFER, 1, &attachment);
+        ++ss_efb::stats.swaps;
+    } else {
+        glBindFramebuffer(GL_READ_FRAMEBUFFER, t.fbo);
+        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, sTunaSSReinterpretFbo);
+        glBlitFramebuffer(0, 0, t.width, t.height, 0, 0, t.width, t.height, GL_COLOR_BUFFER_BIT, GL_NEAREST);
+        glBindFramebuffer(GL_FRAMEBUFFER, t.fbo);
+    }
+"""
      "    glViewport(0, 0, t.width, t.height);\n"
      "    glDisable(GL_BLEND);\n"
      "    glDisable(GL_DEPTH_TEST);\n"
@@ -567,7 +613,7 @@ GX_TEX_EDITS = {
                 if (!ssTextures.get(e.image, key, h)) decode(*e.image, src, key);""", "consulta de texturas"),
     ),
     "gl_renderer.cpp": (
-        ('#include "gl_renderer.h"', '#include "gl_renderer.h"\n#include "ss_upload.h"', "subida de texturas"),
+        ('#include "gl_renderer.h"', '#include "gl_renderer.h"\n#include "ss_upload.h"\n#include "ss_efb.h"', "subida de texturas"),
         ("void Renderer::Impl::init() {", "void Renderer::Impl::init() {\n    ss_tex::probe();", "detección ASTC"),
         ("""        const u32* px = img->rgba.data();
         u32 w = img->width, h = img->height;
@@ -621,7 +667,7 @@ def patch_tuna_gx_alpha(dst_rt, ws):
     dst = os.path.join(dst_rt, "tuna_gx")
     shutil.copytree(src, dst, dirs_exist_ok=True)
     _wr(os.path.join(dst, "src", "gl_renderer.cpp"), work)
-    for header in ("ss_textures.h", "ss_upload.h"):
+    for header in ("ss_textures.h", "ss_upload.h", "ss_efb.h"):
         shutil.copyfile(os.path.join(os.path.dirname(__file__), header), os.path.join(dst, "src", header))
     for filename, code in patched.items():
         _wr(os.path.join(dst, "src", filename), code)
TUNA_PATCH_END
if git apply --check --reverse "$patch" 2>/dev/null; then
  echo "La optimización de EFB ya está aplicada."
elif git apply --check --whitespace=error "$patch"; then
  git apply --whitespace=error "$patch"
  echo "Aplicada la optimización de EFB en $PWD."
else
  echo "La copia no coincide con la versión probada. No se aplicó el parche."
  exit 1
fi
[[ ${1:-} != --solo-parche ]] || exit 0
WS="${WS:-/mnt/c/tuna-kart/third_party/wiicompiled-tuna}"
export WS
bash scripts/preparar_runtime.sh
gx="$WS/runtime-skyward-soup01/tuna_gx/src/gl_shadergen.cpp"
grep -Fq 'highp float zFog = vrFlags.x == 1 ? v_gxz : gl_FragCoord.z' "$gx" || {
  echo "El runtime no incorporó la corrección. No se instaló nada."; exit 1;
}
bash scripts/compilar_aarch64.sh
bin="$(cd "$WS/../.." && pwd)/build-skyward-aarch64/tunaskyward"
LC_ALL=C grep -aFq '[ss-efb] modo=' "$bin" || {
  echo "No se detectó la optimización en el ejecutable. No se instaló nada."; exit 1;
}
[[ ${1:-} == --instalar ]] || exit 0
ps=$(mktemp --suffix=.ps1 "$PWD/instalar-efb-XXXXXXXX")
trap 'rm -f -- "$patch" "$ps"' EXIT
cat >"$ps" <<'ENDPS'
param([string]$Bin, [string]$Ports = "\\KNULLI\share\roms\ports")
$ErrorActionPreference = "Stop"
$dst = Join-Path $Ports "tunaskyward\tunaskyward"
if (!(Test-Path -LiteralPath $dst -PathType Leaf)) { throw "No encuentro la instalacion en $dst" }
$token = [guid]::NewGuid().ToString("N")
$temp = "$dst.$token.tmp"
$old = "$dst.antes-efb-$token.bak"
try {
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $Bin).Hash
    if ($hash -eq (Get-FileHash -Algorithm SHA256 -LiteralPath $dst).Hash) {
        Write-Host "El ejecutable ya esta actualizado."
        exit 0
    }
    Copy-Item -LiteralPath $Bin -Destination $temp
    if ($hash -ne (Get-FileHash -Algorithm SHA256 -LiteralPath $temp).Hash) {
        throw "Copia incompleta. Se conserva el ejecutable anterior."
    }
    [IO.File]::Move($dst, $old)
    try { [IO.File]::Move($temp, $dst) }
    catch {
        if (!(Test-Path -LiteralPath $dst)) { [IO.File]::Move($old, $dst) }
        throw
    }
    Write-Host "Ejecutable actualizado. Respaldo: $old"
} finally {
    if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Force }
}
ENDPS
cmd=(powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$ps")" -Bin "$(wslpath -w "$bin")")
if [[ -n "${TUNA_PORTS_WINDOWS:-}" ]]; then cmd+=(-Ports "$TUNA_PORTS_WINDOWS"); fi
"${cmd[@]}"
