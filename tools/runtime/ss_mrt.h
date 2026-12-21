#pragma once
#include <GLES3/gl32.h>
#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include "port/port.h"

// El hilo de presentación es el único que modifica la prueba. No se crean
// texturas de juego nuevas. Se usan los destinos independientes de ss_menu::Row.
namespace ss_mrt {
struct Counts {
    unsigned frames=0, eligible=0, rows=0, tiles=0, outputs=0, draws=0, failed=0;
    uint64_t ns=0, batches=0, indices=0;
};
struct Trial {
    unsigned mode=0, step=0;
    Counts counts{};
    bool active() const { return mode==1 || (mode==2 && (step==1 || step==2)); }
    void next() {
        if (mode==2 && counts.eligible) step=(step+1)%4;
        counts={};
    }
};
inline Trial trial;
inline unsigned requested() {
    const char* v=std::getenv("TUNA_SS_MRT");
    if (!v || (std::strcmp(v,"1") && std::strcmp(v,"2"))) return 0;
    for (auto key:{"TUNA_SS_Z2","TUNA_SS_XFB","TUNA_SS_PACK24","TUNA_SS_REGION",
                   "TUNA_SS_VBO","TUNA_SS_REGISTRO","TUNA_SS_POSTFX","TUNA_SS_PRESENTA",
                   "TUNA_SS_FETCH","TUNA_SS_FILA","TUNA_SS_POST"}) {
        const char* other=std::getenv(key);
        if (other && !std::strcmp(other,"2")) return 0;
    }
    return unsigned(*v-'0');
}

// Una fila ya verificada tiene hasta 12 columnas. Un acierto conserva su
// textura aunque sea el último de la fila. No se retienen punteros al terminar.
template<class Item>
struct Batch {
    const Item* items[12];
    unsigned size=0;
    bool eligible=false;
    template<class Send,class Single>
    void finish(bool fast,Send send,Single single) {
        auto& c=trial.counts;
        if (size>=2) {
            eligible=true;
            ++c.rows;
            c.tiles+=size;
        }
        if (fast) {
            for (unsigned i=0;i<size;) {
                // Evitar una cola de un destino al repartir 5 o 9 texturas.
                const unsigned n=size-i==5 ? 3u : std::min(4u,size-i);
                if (n>1 && send(items+i,n)) {
                    c.outputs+=n;
                    ++c.draws;
                } else {
                    if (n>1) ++c.failed;
                    for (unsigned j=0;j<n;++j) single(*items[i+j]);
                }
                i+=n;
            }
        }
        size=0;
    }
};

struct Pipeline {
    GLuint program=0, fbo=0;
    GLint columns=-1, top=-1;

    // Igual que kCopyVs para 32x32 a escala 1. La primera fila GX corresponde
    // al extremo superior de la región GL. RGB8_Z24 siempre entrega alfa uno.
    static constexpr const char* fragment=R"(#version 320 es
precision highp float;
precision highp int;
layout(binding=0) uniform highp sampler2D sourceColor;
uniform ivec4 columns;
uniform int top;
layout(location=0) out vec4 t0;
layout(location=1) out vec4 t1;
layout(location=2) out vec4 t2;
layout(location=3) out vec4 t3;
vec4 sampleTile(int x) {
    ivec2 uv=ivec2(x+int(gl_FragCoord.x),top-int(gl_FragCoord.y));
    return vec4(texelFetch(sourceColor,uv,0).rgb,1.0);
}
void main() {
    t0=sampleTile(columns.x);
    t1=sampleTile(columns.y);
    t2=sampleTile(columns.z);
    t3=sampleTile(columns.w);
})";

    bool draw(GLuint vao,GLuint source,int y,const GLuint* out,const GLint* x,unsigned n) {
        if (!program || !fbo || !source || n<2 || n>4) return false;
        for (unsigned i=0;i<n;++i) {
            if (!out[i] || out[i]==source) return false;
            for (unsigned j=0;j<i;++j) if (out[i]==out[j]) return false;
        }
        constexpr GLenum buffers[]={GL_COLOR_ATTACHMENT0,GL_COLOR_ATTACHMENT1,
                                    GL_COLOR_ATTACHMENT2,GL_COLOR_ATTACHMENT3};
        glBindFramebuffer(GL_FRAMEBUFFER,fbo);
        for (unsigned i=0;i<4;++i)
            glFramebufferTexture2D(GL_FRAMEBUFFER,buffers[i],GL_TEXTURE_2D,i<n ? out[i] : 0,0);
        glDrawBuffers(GLsizei(n),buffers);
        if (glCheckFramebufferStatus(GL_FRAMEBUFFER)!=GL_FRAMEBUFFER_COMPLETE) return false;
        glInvalidateFramebuffer(GL_FRAMEBUFFER,GLsizei(n),buffers);
        glDisable(GL_BLEND);
        glDisable(GL_SCISSOR_TEST);
        glDisable(GL_DEPTH_TEST);
        glDisable(GL_CULL_FACE);
        glColorMask(GL_TRUE,GL_TRUE,GL_TRUE,GL_TRUE);
        glViewport(0,0,32,32);
        glUseProgram(program);
        glUniform4i(columns,x[0],x[1],n>2 ? x[2] : x[0],n>3 ? x[3] : x[0]);
        glUniform1i(top,y);
        glActiveTexture(GL_TEXTURE0);
        glBindSampler(0,0);
        glBindTexture(GL_TEXTURE_2D,source);
        glBindVertexArray(vao);
        glDrawArrays(GL_TRIANGLE_STRIP,0,4);
        return true;
    }

    // Comprobación una sola vez al arrancar, antes de dibujar el juego.
    // El cuadro normal no hace lecturas a CPU ni espera explícita de GPU.
    bool probe(GLuint vao) {
        GLint prev[7]{},vp[4]{};
        GLboolean mask[4]{};
        glGetIntegerv(GL_CURRENT_PROGRAM,&prev[0]);
        glGetIntegerv(GL_VERTEX_ARRAY_BINDING,&prev[1]);
        glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&prev[2]);
        glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING,&prev[3]);
        glGetIntegerv(GL_ACTIVE_TEXTURE,&prev[4]);
        glActiveTexture(GL_TEXTURE0);
        glGetIntegerv(GL_TEXTURE_BINDING_2D,&prev[5]);
        glGetIntegerv(GL_SAMPLER_BINDING,&prev[6]);
        glGetIntegerv(GL_VIEWPORT,vp);
        glGetBooleanv(GL_COLOR_WRITEMASK,mask);
        const GLenum caps[]={GL_BLEND,GL_SCISSOR_TEST,GL_DEPTH_TEST,GL_CULL_FACE};
        GLboolean enabled[4]{};
        for(unsigned i=0;i<4;++i) enabled[i]=glIsEnabled(caps[i]);
        GLuint tex[5]{};
        glGenTextures(5,tex);
        for (unsigned i=0;i<5;++i) {
            glBindTexture(GL_TEXTURE_2D,tex[i]);
            glTexStorage2D(GL_TEXTURE_2D,1,GL_RGBA8,i ? 32 : 128,32);
        }
        uint8_t data[32][128][4]{}, result[32][32][4]{};
        for(unsigned y=0;y<32;++y) for(unsigned x=0;x<128;++x) {
            auto* v=data[y][x];
            v[0]=x; v[1]=y; v[2]=uint8_t(5*x+7*y); v[3]=0;
        }
        glBindTexture(GL_TEXTURE_2D,tex[0]);
        glTexSubImage2D(GL_TEXTURE_2D,0,0,0,128,32,GL_RGBA,GL_UNSIGNED_BYTE,data);
        GLint col[]={64,0,96,32};
        bool ok=true;
        for (unsigned n:{4u,2u,3u}) {
            std::rotate(col,col+1,col+4);
            if (!draw(vao,tex[0],31,tex+1,col,n)) { ok=false; break; }
            for(unsigned k=0;k<n && ok;++k) {
                glReadBuffer(GL_COLOR_ATTACHMENT0+k);
                glReadPixels(0,0,32,32,GL_RGBA,GL_UNSIGNED_BYTE,result);
                for (unsigned y=0;y<32 && ok;++y) for(unsigned x=0;x<32;++x) {
                    const auto* v=result[y][x];
                    if (std::memcmp(v,data[31-y][x+col[k]],3) || v[3]!=255) { ok=false; break; }
                }
            }
            glReadBuffer(GL_COLOR_ATTACHMENT0);
            if (!ok) break;
        }
        glDeleteTextures(5,tex);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER,prev[2]);
        glBindFramebuffer(GL_READ_FRAMEBUFFER,prev[3]);
        glUseProgram(prev[0]);
        glBindVertexArray(prev[1]);
        glBindTexture(GL_TEXTURE_2D,prev[5]);
        glBindSampler(0,prev[6]);
        glActiveTexture(prev[4]);
        glViewport(vp[0],vp[1],vp[2],vp[3]);
        glColorMask(mask[0],mask[1],mask[2],mask[3]);
        for (unsigned i=0;i<4;++i) if (enabled[i]) glEnable(caps[i]); else glDisable(caps[i]);
        return ok;
    }
    void destroy() {
        if (fbo) glDeleteFramebuffers(1,&fbo);
        if (program) glDeleteProgram(program);
        *this={};
    }
    template<class Compile,class Link>
    bool init(GLuint vao,const char* vsText,Compile compile,Link link) {
        GLint limit=0;
        glGetIntegerv(GL_MAX_DRAW_BUFFERS,&limit);
        if (limit<4) return false;
        glGetIntegerv(GL_MAX_COLOR_ATTACHMENTS,&limit);
        if (limit<4) return false;
        GLuint vs=compile(GL_VERTEX_SHADER,vsText), fs=compile(GL_FRAGMENT_SHADER,fragment);
        if (vs && fs) program=link(vs,fs);
        if (vs) glDeleteShader(vs);
        if (fs) glDeleteShader(fs);
        if (!program) return false;
        columns=glGetUniformLocation(program,"columns");
        top=glGetUniformLocation(program,"top");
        glGenFramebuffers(1,&fbo);
        if (columns>=0 && top>=0 && fbo && probe(vao)) return true;
        destroy();
        return false;
    }
};
} // namespace ss_mrt
