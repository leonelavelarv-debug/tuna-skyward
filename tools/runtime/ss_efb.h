#pragma once
// Solo hilo de render. Las dos optimizaciones se pueden medir por separado.
#include <GLES3/gl32.h>
#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <string>
#include "port/port.h"
#include "ss_render.h"
#include "ss_pack24.h"

namespace ss_efb {
inline unsigned mode() {
    static const unsigned value = [] {
        const char* e = std::getenv("TUNA_SS_EFB");
        return e && *e >= '0' && *e <= '3' && !e[1] ? unsigned(*e - '0') : 3u;
    }();
    return value;
}

inline unsigned fetchMode() {
    static const unsigned value=[] {
        const char* e=std::getenv("TUNA_SS_FETCH");
        return e && (*e=='1' || *e=='2') && !e[1] ? unsigned(*e-'0') : 0u;
    }();
    return value;
}

// Solo variantes coherentes de color. No aceptar por prefijo las variantes
// de profundidad, stencil o las que necesitan barreras explícitas.
struct Fetch {
    GLuint program=0;
    GLint to6=-1;
    const char* api="ninguna";
    unsigned eligible=0, used=0;
    bool alternate=false;
    bool enabled() const {
        return program && (fetchMode()==1 || (fetchMode()==2 && alternate));
    }
    bool select(bool flat) {
        if (!flat || !fetchMode() || !(mode()&1)) return false;
        ++eligible;
        if (!enabled()) return false;
        ++used;
        return true;
    }
    void finish() {
        if (fetchMode())
            port_log("[ss-fetch] modo=%u api=%s ruta=%u n=120 aptas=%u directas=%u",
                     fetchMode(),api,unsigned(enabled()),eligible,used);
        if (fetchMode()==2 && program && eligible) alternate=!alternate;
        eligible=used=0;
    }

    // Prueba única al iniciar el contexto, antes de presentar el juego.
    // Las dos lecturas de 1 KiB nunca se hacen en el bucle de render.
    static bool verify(GLuint prog,GLint loc,GLuint vao) {
        if (loc<0 || !vao) return false;
        for (GLenum prop:{GL_PIXEL_PACK_BUFFER_BINDING,GL_PIXEL_UNPACK_BUFFER_BINDING,
                 GL_PACK_ROW_LENGTH,GL_PACK_SKIP_ROWS,GL_PACK_SKIP_PIXELS,
                 GL_UNPACK_ROW_LENGTH,GL_UNPACK_SKIP_ROWS,GL_UNPACK_SKIP_PIXELS}) {
            GLint n=0;
            glGetIntegerv(prop,&n);
            if (n) return false;
        }
        GLint view[4],read,draw,oldProgram,oldVao,bound;
        GLboolean mask[4];
        glGetIntegerv(GL_VIEWPORT,view);
        glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING,&read);
        glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&draw);
        glGetIntegerv(GL_CURRENT_PROGRAM,&oldProgram);
        glGetIntegerv(GL_VERTEX_ARRAY_BINDING,&oldVao);
        glGetIntegerv(GL_TEXTURE_BINDING_2D,&bound);
        glGetBooleanv(GL_COLOR_WRITEMASK,mask);
        const GLenum flags[]={GL_BLEND,GL_CULL_FACE,GL_DEPTH_TEST,GL_STENCIL_TEST,GL_SCISSOR_TEST};
        GLboolean on[5];
        for (int i=0;i<5;++i) { on[i]=glIsEnabled(flags[i]); glDisable(flags[i]); }
        glColorMask(1,1,1,1);
        GLubyte src[1024],dst[1024]{};
        for (unsigned i=0;i<256;++i) {
            src[i*4]=GLubyte(i); src[i*4+1]=GLubyte(i*73+5);
            src[i*4+2]=GLubyte(i*157+9); src[i*4+3]=GLubyte(255-i);
        }
        GLuint tex=0,fbo=0;
        glGenTextures(1,&tex);
        glGenFramebuffers(1,&fbo);
        bool ok=tex && fbo;
        if (ok) {
            glBindTexture(GL_TEXTURE_2D,tex);
            glTexStorage2D(GL_TEXTURE_2D,1,GL_RGBA8,16,16);
            glTexSubImage2D(GL_TEXTURE_2D,0,0,0,16,16,GL_RGBA,GL_UNSIGNED_BYTE,src);
            glBindTexture(GL_TEXTURE_2D,bound);
            glBindFramebuffer(GL_FRAMEBUFFER,fbo);
            glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,tex,0);
            ok=glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE;
        }
        glViewport(0,0,16,16);
        glUseProgram(prog);
        glBindVertexArray(vao);
        for (unsigned pass=0;ok && pass<2;++pass) {
            glUniform1i(loc,pass==0);
            glDrawArrays(GL_TRIANGLE_STRIP,0,4);
            glReadPixels(0,0,16,16,GL_RGBA,GL_UNSIGNED_BYTE,dst);
            for (unsigned i=0;ok && i<1024;i+=4) {
                unsigned rgb=(src[i]<<16)|(src[i+1]<<8)|src[i+2];
                for (unsigned j=0;j<4;++j) {
                    unsigned six=(rgb>>(18-6*j))&63u;
                    unsigned expected=pass ? (j==3 ? 255u : src[i+j]) : ((six<<2)|(six>>4));
                    if (dst[i+j]!=expected) ok=false;
                }
            }
        }
        glBindFramebuffer(GL_READ_FRAMEBUFFER,read);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER,draw);
        glDeleteFramebuffers(1,&fbo);
        glDeleteTextures(1,&tex);
        glUseProgram(oldProgram);
        glBindVertexArray(oldVao);
        glViewport(view[0],view[1],view[2],view[3]);
        glColorMask(mask[0],mask[1],mask[2],mask[3]);
        for (int i=0;i<5;++i) if (on[i]) glEnable(flags[i]);
        return ok;
    }

    template<class Compile,class Link>
    void init(GLuint vao,const char* vs,const char* fs,Compile compile,Link link,bool packed=false) {
        *this={};
        if (!fetchMode() || !(mode()&1)) return;
        GLint count=0;
        glGetIntegerv(GL_NUM_EXTENSIONS,&count);
        bool ext=false,arm=false;
        for (GLint i=0;i<count;++i) {
            const auto* s=reinterpret_cast<const char*>(glGetStringi(GL_EXTENSIONS,i));
            if (!s) continue;
            ext|=!std::strcmp(s,"GL_EXT_shader_framebuffer_fetch");
            arm|=!std::strcmp(s,"GL_ARM_shader_framebuffer_fetch");
        }
        for (int i=0;i<2 && !program;++i) {
            if (!(i ? arm : ext)) continue;
            std::string src(fs);
            if (packed) src.insert(src.find('\n')+1,"#define SS_PACK24 1\n");
            src.insert(src.find('\n')+1,i ?
                "#extension GL_ARM_shader_framebuffer_fetch : require\n#define SS_ARM 1\n" :
                "#extension GL_EXT_shader_framebuffer_fetch : require\n#define SS_EXT 1\n");
            GLuint v=compile(GL_VERTEX_SHADER,vs),f=compile(GL_FRAGMENT_SHADER,src);
            GLuint p=v && f ? link(v,f) : 0;
            if (v) glDeleteShader(v);
            if (f) glDeleteShader(f);
            if (!p) continue;
            const GLint loc=glGetUniformLocation(p,"u_to6");
            if (!verify(p,loc,vao)) { glDeleteProgram(p); continue; }
            program=p;
            to6=loc;
            api=i ? "ARM" : "EXT";
        }
        if (!packed) port_log("[ss-fetch-inicio] ext=%u arm=%u api=%s prueba=%u",
                 unsigned(ext),unsigned(arm),api,unsigned(program!=0));
    }
};
inline Fetch fetch;
inline Fetch packedFetch;

// Conservar el programa anterior listo para el control y el retorno seguro.
// La validación de cada candidato prueba ambas direcciones sin leer el EFB del juego.
template<class Compile,class Link>
void initPack(GLuint vao,const char* vs,const char* fs,Compile compile,Link link) {
    auto& trial=ss_pack24::trial;
    trial={};
    const auto request=ss_pack24::requested();
    if (request && fetchMode()==1 && fetch.enabled()) {
        packedFetch.init(vao,vs,fs,compile,link,true);
        if (packedFetch.program) trial.mode=request;
    }
    if (std::getenv("TUNA_SS_PACK24"))
        port_log("[ss-pack24-inicio] modo=%u api=%s prueba=%u",trial.mode,
                 trial.mode ? packedFetch.api : "ninguna",unsigned(trial.mode!=0));
}

struct Stats {
    unsigned swaps = 0, reused = 0, created = 0, count = 0;
    static constexpr unsigned window = 120;
    int64_t elapsed[window]{};

    void finish(int64_t ns, unsigned bytes) {
        elapsed[count++] = ns;
        if (count < window) return;
        fetch.finish();
        std::sort(elapsed, elapsed + window);
        port_log("[ss-efb] modo=%u n=%u render_ms p50=%.2f p95=%.2f blits_evitados=%u reutilizados=%u nuevos=%u reserva_KiB=%u",
                 mode(), count, elapsed[59] / 1e6, elapsed[113] / 1e6, swaps, reused, created, bytes / 1024);
        count = swaps = reused = created = 0;
    }
};
inline Stats stats;

// Solo guarda destinos RGBA8 de copias que han quedado sin dueño al cambiar
// de tamaño. Nunca toca la tabla de direcciones vivas ni las copias de XFB.
// Cada destino recuperado se sobrescribe entero antes de volver a leerse.
struct Pool {
    struct Slot {
        GLuint tex = 0, fbo = 0;
        int w = 0, h = 0;
        uint64_t frame = 0;
        GLenum format=GL_RGBA8;
        uint64_t size() const { return uint64_t(w) * h * ss_render::bpp(format); }
    };
    static constexpr unsigned limit = 2 * 1024 * 1024;
    Slot slots[8]{};
    unsigned bytes = 0;

    void drop(Slot& s) {
        glDeleteFramebuffers(1, &s.fbo);
        glDeleteTextures(1, &s.tex);
        bytes -= unsigned(s.size());
        s = {};
    }
    void trim(uint64_t frame) {
        if (!bytes) return;
        for (auto& s : slots)
            if (s.tex && frame > s.frame + 120) drop(s);
    }

    template<class Copy>
    void resize(Copy& c, int w, int h, uint64_t frame, GLenum format) {
        Slot old{c.tex, c.fbo, c.w, c.h, frame,c.format};
        c = {};
        if (mode() & 2) {
            for (auto& s : slots) {
                if (!s.tex || s.w != w || s.h != h || s.format != format) continue;
                c.format = s.format;
                c.tex = s.tex;
                c.fbo = s.fbo;
                c.w = w;
                c.h = h;
                bytes -= unsigned(s.size());
                s = {};
                ++stats.reused;
                break;
            }
            if (old.size() <= limit - bytes) {
                for (auto& s : slots) {
                    if (s.tex) continue;
                    s = old;
                    bytes += unsigned(old.size());
                    return;
                }
            }
        }
        glDeleteFramebuffers(1, &old.fbo);
        glDeleteTextures(1, &old.tex);
    }
};
} // namespace ss_efb
