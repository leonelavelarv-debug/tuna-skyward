// Compilar con scripts/test_gles.sh. Se incluyen las rutinas generadas para
// probar las mismas llamadas GLES del port, sin arrancar el juego.
#include <cassert>
#include <unistd.h>
#include <cstdarg>
#include "gl_renderer.cpp"

extern "C" void port_log(const char* format, ...) {
    va_list ap;
    va_start(ap, format);
    vfprintf(stderr, format, ap);
    va_end(ap);
    fputc('\n', stderr);
}

using namespace gpu;

static void copies() {
    Renderer::Impl impl;
    impl.cur = std::make_unique<Prepared>();
    // Dos direcciones reutilizadas por el posprocesado en las capturas.
    const int requests[][3] = {
        {1,608,340}, {1,272,232}, {2,608,340},
        {2,304,170}, {2,170,304}, {2,152,85}
    };
    GLuint live[3]{};
    for (int frame = 1; frame <= 5; ++frame) {
        impl.cur->number = frame;
        ss_efb::stats.created = ss_efb::stats.reused = 0;
        for (auto [key,w,h] : requests) {
            auto& c = impl.copyTex(key, w, h);
            assert(c.tex && c.tex != live[3-key] && c.w == w && c.h == h);
            live[key] = c.tex;
            glBindFramebuffer(GL_FRAMEBUFFER, c.fbo);
            GLint name = 0;
            glGetFramebufferAttachmentParameteriv(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                                                   GL_FRAMEBUFFER_ATTACHMENT_OBJECT_NAME, &name);
            assert(GLuint(name) == c.tex && glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE);
            glBindTexture(GL_TEXTURE_2D, c.tex);
            GLint x, y;
            glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_WIDTH, &x);
            glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_HEIGHT, &y);
            assert(x == w && y == h && impl.ssPool.bytes <= ss_efb::Pool::limit);
        }
    }
    printf("modo %u, destinos creados %u, reutilizados %u, reserva %u bytes\n",
           ss_efb::mode(), ss_efb::stats.created, ss_efb::stats.reused, impl.ssPool.bytes);
    const unsigned expected = (ss_efb::mode() & 2) ? 6 : 0;
    assert(ss_efb::stats.reused == expected && ss_efb::stats.created == 6 - expected);
    impl.ssPool.trim(126);
    assert(!impl.ssPool.bytes && glIsTexture(live[1]) && glIsTexture(live[2]));
}

static void pixels(int w, int h) {
    Renderer r;
    EfbTarget t = r.createTarget(w, h);
    const GLuint fbo = t.fbo, depth = t.depth;
    GLuint vao;
    glGenVertexArrays(1, &vao);
    std::vector<uint8_t> input(w*h*4), result(input.size());
    for (size_t i=0; i<input.size(); ++i) input[i] = uint8_t((i*131u) ^ (i>>5) ^ (i>>11));
    glBindTexture(GL_TEXTURE_2D, t.color);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, input.data());
    glBindFramebuffer(GL_FRAMEBUFFER, t.fbo);
    glClearDepthf(0.375f);
    glClearStencil(73);
    glClear(GL_DEPTH_BUFFER_BIT | GL_STENCIL_BUFFER_BIT);
    glEnable(GL_STENCIL_TEST);
    glStencilFunc(GL_NEVER, 0, 255);
    for (int pass = 0; pass < 6; ++pass) {
        const GLuint before = t.color;
        const bool direct=ss_efb::fetch.enabled();
        TunaSSReinterpretEfb(t, vao, pass % 2 == 0);
        assert(t.fbo == fbo && t.depth == depth && glIsEnabled(GL_STENCIL_TEST));
        assert(t.color != sTunaSSReinterpretTex && (t.color != before) == (!direct && bool(ss_efb::mode() & 1)));
        assert(glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE);
        glBindTexture(GL_TEXTURE_2D, t.color);
        GLint filter;
        glGetTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, &filter);
        assert(filter == GL_LINEAR);
        glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, result.data());
        assert(glGetError() == GL_NO_ERROR);
        for (size_t i=0; i<input.size(); i+=4) {
            const unsigned rgb = (input[i]<<16) | (input[i+1]<<8) | input[i+2];
            for (int k=0; k<4; k++) {
                const unsigned six = (rgb >> (18-6*k)) & 63u;
                const unsigned expected = pass%2 ? (k==3 ? 255 : input[i+k]) : ((six<<2) | (six>>4));
                assert(result[i+k] == expected);
            }
        }
        // El pase OR RGB8 reutiliza el temporal para conservar el destino.
        // Debe poder sobrescribirlo sin tocar el color que queda en pantalla.
        if (pass % 2) {
            TunaSSPrepareScratch(t);
            glBindFramebuffer(GL_FRAMEBUFFER, t.fbo);
            glActiveTexture(GL_TEXTURE12);
            glBindTexture(GL_TEXTURE_2D, sTunaSSReinterpretTex);
            glCopyTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 0, 0, w, h);
            assert(glGetError() == GL_NO_ERROR);
        }
    }
    // Lecturas seguidas del mismo destino sin una lectura de CPU entre
    // pases. El cuarto pase debe devolver exactamente el RGB de entrada.
    if (ss_efb::fetch.enabled()) {
        const auto before=t.color;
        for (int j=0;j<4;++j) TunaSSReinterpretEfb(t,vao,j%2==0);
        assert(before==t.color && glIsEnabled(GL_STENCIL_TEST));
        glReadPixels(0,0,w,h,GL_RGBA,GL_UNSIGNED_BYTE,result.data());
        for (size_t i=0;i<input.size();++i)
            assert(result[i]==((i%4==3) ? 255 : input[i]));
    }
    // GLES en Mesa admite leer D24S8. Comprobar también el stencil tras los cambios.
    uint32_t z = 0;
    glReadPixels(0, 0, 1, 1, GL_DEPTH_STENCIL, GL_UNSIGNED_INT_24_8, &z);
    assert(glGetError() == GL_NO_ERROR && (z & 255) == 73 && std::abs(int(z>>8)-6291456) <= 1);
    glDisable(GL_STENCIL_TEST);
    r.destroyTarget(t);
}

// Medición opcional de seis cambios de formato. glFinish solo se usa en
// esta prueba aislada, nunca en el juego.
static void benchmark() {
    Renderer r;
    EfbTarget t = r.createTarget(640,528);
    glClearColor(.41f,.37f,.66f,1.f);
    glClear(GL_COLOR_BUFFER_BIT);
    GLuint vao;
    glGenVertexArrays(1,&vao);
    std::vector<double> ms;
    for (int i=0; i<65; ++i) {
        const auto start = std::chrono::steady_clock::now();
        for (int j=0; j<6; ++j) TunaSSReinterpretEfb(t,vao,j%2==0);
        glFinish();
        const auto delta = std::chrono::steady_clock::now() - start;
        if (i>=5) ms.push_back(std::chrono::duration<double,std::milli>(delta).count());
        assert(glGetError()==GL_NO_ERROR);
    }
    std::sort(ms.begin(),ms.end());
    printf("%s modo %u, seis cambios p50 %.3f p95 %.3f ms\n",
           glGetString(GL_RENDERER),ss_efb::mode(),ms[29],ms[56]);
    r.destroyTarget(t);
}

#include "render_cases.inc"

// Guardar dos binarios reales y comprobar reutilización, anexado y reparación.
static void shaderCacheCases() {
    GLint formats=0;
    glGetIntegerv(GL_NUM_PROGRAM_BINARY_FORMATS,&formats);
    if (!formats) return;
    char file[]="/tmp/ss-cache-test-XXXXXX";
    int fd=mkstemp(file);
    assert(fd>=0);
    close(fd);
    gpu::sShaderCachePath=file;
    gpu::ShaderUid uid{};
    uid.alphaFunc=0x3f;
    uid.numTevStages=1;
    uid.tevColor[0]=0x08ffff;
    uid.tevAlpha[0]=0x08fff0;
    auto closeCache=[](Renderer::Impl& im) {
        assert(fclose(im.cacheOut)==0);
        im.cacheOut=nullptr;
        for (auto& kv:im.programs) glDeleteProgram(kv.second);
    };
    long size=0;
    for (int pass=0;pass<4;++pass) {
        Renderer::Impl im{};
        im.loadShaderCache();
        assert(im.cacheOut && im.programs.size()==size_t(std::min(pass,2)));
        if (pass==1 || pass==2) {
            assert(ftell(im.cacheOut)==size);
            assert(fgetc(im.cacheOut)==EOF && feof(im.cacheOut) && !ferror(im.cacheOut));
            assert(fseek(im.cacheOut,0,SEEK_END)==0);
        }
        if (pass<2) {
            uid.fogSel=pass ? 4 : 0;
            const auto program=im.buildProgram(uid);
            assert(program);
            im.storeBinary(uid,program);
            glDeleteProgram(program);
            const long next=ftell(im.cacheOut);
            assert(next>size+4);
            size=next;
        } else if (pass==2) {
            assert(fputc(0x55,im.cacheOut)!=EOF); // cabecera parcial
        } else {
            assert(ftell(im.cacheOut)==size);
        }
        closeCache(im);
    }
    assert(unlink(file)==0);
    gpu::sShaderCachePath.clear();
    assert(glGetError()==GL_NO_ERROR);
    puts("OK shaders GLES, anexado y recuperación tras cabecera parcial");
}

#include "vbo_cases.inc"
#include "pack24_cases.inc"
int main() {
    EGLDisplay d = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    assert(eglInitialize(d, nullptr, nullptr));
    EGLConfig c;
    EGLint n, attrs[] = {EGL_SURFACE_TYPE,EGL_PBUFFER_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_ES3_BIT,EGL_NONE};
    assert(eglChooseConfig(d, attrs, &c, 1, &n) && n);
    EGLint options[] = {EGL_CONTEXT_CLIENT_VERSION,3,EGL_NONE};
    auto ctx = eglCreateContext(d,c,EGL_NO_CONTEXT,options);
    assert(eglMakeCurrent(d,EGL_NO_SURFACE,EGL_NO_SURFACE,ctx));
    sTunaSSReinterpretProg = linkProgram(compileShader(GL_VERTEX_SHADER, kCopyVs),
                                        compileShader(GL_FRAGMENT_SHADER, kTunaSSReinterpretFs));
    assert(sTunaSSReinterpretProg);
    sTunaSSReinterpretTo6 = glGetUniformLocation(sTunaSSReinterpretProg, "u_to6");
    auto& fetch=ss_efb::fetch;
    GLuint checkVao=0;
    glGenVertexArrays(1,&checkVao);
    glViewport(3,4,25,29);
    glEnable(GL_SCISSOR_TEST);
    glColorMask(0,1,0,1);
    fetch.init(checkVao,kCopyVs,kTunaSSReinterpretFs,compileShader,linkProgram);
    GLint view[4];
    GLboolean mask[4];
    glGetIntegerv(GL_VIEWPORT,view);
    glGetBooleanv(GL_COLOR_WRITEMASK,mask);
    assert(view[0]==3 && view[1]==4 && view[2]==25 && view[3]==29);
    assert(glIsEnabled(GL_SCISSOR_TEST) && !mask[0] && mask[1] && !mask[2] && mask[3]);
    glDisable(GL_SCISSOR_TEST);
    glColorMask(1,1,1,1);
    assert(!fetch.select(false) && !fetch.eligible);
    if (ss_efb::fetchMode() && (ss_efb::mode()&1)) {
        if (std::getenv("SS_REQUIRE_FETCH")) assert(fetch.program);
        if (std::getenv("SS_REQUIRE_FALLBACK")) assert(!fetch.program);
    }
    if (!ss_efb::fetchMode() || !(ss_efb::mode()&1)) assert(!fetch.program);
    // Un shader que solo lee una textura no debe aprobar el autocontrol.
    if (ss_efb::fetchMode())
        assert(!ss_efb::Fetch::verify(sTunaSSReinterpretProg,sTunaSSReinterpretTo6,checkVao));
    assert(glGetError()==GL_NO_ERROR);
    glDeleteVertexArrays(1,&checkVao);
    const unsigned rounds=ss_efb::fetchMode()==2 ? 3 : 1;
    for (unsigned i=0;i<rounds;++i) {
        const bool direct=fetch.program && (ss_efb::fetchMode()==1 || i==1);
        assert(fetch.enabled()==direct);
        ss_efb::stats.swaps=0;
        pixels(640,528);
        pixels(37,29);
        assert(ss_efb::stats.swaps==((ss_efb::mode()&1) && !direct ? 12u : 0u));
        assert(fetch.used==(direct ? 20u : 0u));
        fetch.finish();
        const bool old=fetch.enabled();
        fetch.finish();
        assert(old==fetch.enabled());
    }
    printf("OK fetch modo=%u api=%s píxeles, alfa, profundidad y stencil\n",ss_efb::fetchMode(),fetch.api);
    copies();
    renderCases();
    shaderCacheCases();
    vboCases();
    pack24Cases();
    assert(glGetError() == GL_NO_ERROR);
    puts("OK EFB color, alfa, Z, stencil y reserva");
    if (std::getenv("SS_BENCH")) benchmark();
}
