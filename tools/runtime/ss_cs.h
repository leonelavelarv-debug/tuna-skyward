#pragma once
#include <GLES3/gl32.h>
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <cstdlib>
#include <ctime>
#include "port/port.h"

// Las copias de posprocesado usan las mismas texturas inmutables RGBA8 que
// el dibujo normal. Nunca se crean destinos adicionales durante la ejecución.
namespace ss_cs {
inline bool refill() {
    static const bool enabled=[] {
        const char* p=std::getenv("TUNA_SS_COLA");
        return p && !std::strcmp(p,"1");
    }();
    return enabled;
}
inline unsigned requested() {
    const char* v=std::getenv("TUNA_SS_CS");
    if (!v || (std::strcmp(v,"1") && std::strcmp(v,"2"))) return 0;
    for (const char* key:{"TUNA_SS_LOTES","TUNA_SS_POST","TUNA_SS_POSTFX","TUNA_SS_MRT"}) {
        const char* other=std::getenv(key);
        if (other && std::strcmp(other,"0")) return 0;
    }
    for (const char* key:{"TUNA_SS_FILA","TUNA_SS_VBO","TUNA_SS_XFB","TUNA_SS_Z2",
                          "TUNA_SS_FETCH","TUNA_SS_PRESENTA","TUNA_SS_REGISTRO",
                          "TUNA_SS_PACK24","TUNA_SS_REGION"}) {
        const char* other=std::getenv(key);
        if (other && !std::strcmp(other,"2")) return 0;
    }
    return unsigned(v[0]-'0');
}
inline int64_t cpuTime() {
#ifdef CLOCK_THREAD_CPUTIME_ID
    timespec ts{};
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID,&ts)==0)
        return int64_t(ts.tv_sec)*1000000000+ts.tv_nsec;
#endif
    return 0;
}
struct Times {
    int64_t request=0,begin=0,end=0,ready=0,fence=0;
    unsigned failed=0,early=0;
};
struct Window {
    unsigned frames=0,eligible=0,candidates=0,outputs=0,calls=0,miss=0;
    unsigned samples=0,early=0,timeouts=0;
    int64_t render=0,cpu=0,queue=0,prepare=0,take=0,overlap=0,fence=0,copy=0;
    uint64_t batches=0,indices=0;
};
// El hilo de preparación solo rellena Times en su propio Prepared. El hilo
// principal lee el registro después del traspaso bajo workLock.
struct Trial {
    unsigned mode=0,step=0;
    Window w{};
    int64_t lastStart=0,lastEnd=0;
    bool active() const { return mode==1 || (mode==2 && (step==1 || step==2)); }
    void take(const Times& t,int64_t now) {
        if (t.request<=0 || t.begin<t.request || t.end<t.begin || t.ready<t.end || now<t.ready) return;
        ++w.samples;
        w.queue+=t.begin-t.request;
        w.prepare+=t.end-t.begin;
        w.fence+=t.fence;
        w.timeouts+=t.failed;
        w.early+=t.early;
        w.take+=now-t.ready;
        w.overlap+=std::max<int64_t>(0,std::min(t.end,lastEnd)-std::max(t.begin,lastStart));
    }
    void finish(int64_t start,int64_t elapsed,int64_t cpuStart,unsigned candidates,
                uint64_t batches,uint64_t indices) {
        const int64_t end=cpuTime();
        if (cpuStart && end>=cpuStart) w.cpu+=end-cpuStart;
        lastStart=start;
        lastEnd=start+elapsed;
        w.render+=elapsed;
        ++w.frames;
        w.eligible+=candidates>0;
        w.candidates+=candidates;
        w.batches+=batches;
        w.indices+=indices;
    }
    void report() {
        if (!mode) return;
        const double n=w.frames ? w.frames : 1;
        const double f=n*1e6, p=1e6*(w.samples ? w.samples : 1);
        port_log("[ss-cs] modo=%u ruta=%u paso=%u cuadros=%u aptos=%u candidatas=%u salidas=%u envios=%u frias=%u render_ms=%.3f cpu_ms=%.3f copias_ms=%.3f lotes=%.1f indices=%.1f",
                 mode,unsigned(active()),step,w.frames,w.eligible,w.candidates,w.outputs,w.calls,w.miss,
                 w.render/f,w.cpu/f,w.copy/f,w.batches/n,w.indices/n);
        port_log("[ss-cola] modo=%u muestras=%u pedido_ms=%.3f preparar_ms=%.3f solape_ms=%.3f listo_ms=%.3f valla_ms=%.3f fallos=%u anticipados=%u",
                 unsigned(refill()),w.samples,w.queue/p,w.prepare/p,w.overlap/p,w.take/p,
                 w.fence/p,w.timeouts,w.early);
        if (mode==2 && w.eligible) step=(step+1)%4;
        w={};
    }
};
inline Trial trial;

// Una salida por capa de la rejilla. El alto negativo pide alfa opaca.
// La entrada usa coordenadas GX con origen superior.
struct Batch {
    GLint rect[4][4]{};
    GLuint tex[4]{};
    unsigned count=0;
    bool add(GLuint source,GLuint target,int x,int yTop,int width,int height,bool opaque) {
        if (!target || !source || source==target || count==4 || width<=0 || height<=0) return false;
        for (unsigned i=0;i<count;++i) if (tex[i]==target) return false;
        auto& r=rect[count];
        r[0]=x; r[1]=yTop; r[2]=width; r[3]=opaque ? -height : height;
        tex[count++]=target;
        return true;
    }
};
// Solo regiones observadas, a escala 1. Excluir reducción, intensidad, Z,
// XFB, y formatos con conversión de canales. Nunca atravesar un borrado.
template<class Item>
inline bool region(const Item& it) {
    const auto* cp=it.copy;
    const unsigned fmt=cp[9]&0x78, pf=it.copyPixFmt&7;
    if (pf>1 || (cp[9]&((1u<<9)|(1u<<14)|(1u<<15)))) return false;
    const int x=cp[1]&1023, y=(cp[1]>>10)&1023;
    const int w=1+(cp[2]&1023), h=1+((cp[2]>>10)&1023);
    if (x==0 && y==58 && h==340 && (w==600 || w==608))
        return pf==1 && (fmt==0x40 || fmt==0x60);
    return x==336 && y==224 && fmt==0x60 &&
        ((w==152 && h==85) || (w==42 && h==76) || (w==170 && h==304));
}
struct Pipeline {
    GLuint program=0;
    GLint location=-1;
    static constexpr const char* shader=R"(#version 310 es
precision highp int;
precision highp float;
layout(local_size_x=8,local_size_y=8,local_size_z=1) in;
layout(binding=0) uniform highp sampler2D src;
layout(rgba8,binding=0) uniform writeonly highp image2D dst0;
layout(rgba8,binding=1) uniform writeonly highp image2D dst1;
layout(rgba8,binding=2) uniform writeonly highp image2D dst2;
layout(rgba8,binding=3) uniform writeonly highp image2D dst3;
uniform ivec4 rect[4];
void main() {
    int i=int(gl_GlobalInvocationID.z);
    ivec2 pos=ivec2(gl_GlobalInvocationID.xy);
    ivec4 r=rect[i];
    if (pos.x>=r.z || pos.y>=abs(r.w)) return;
    vec4 v=texelFetch(src,ivec2(r.x+pos.x,r.y-pos.y),0);
    if (r.w<0) v.a=1.0;
    if (i==0) imageStore(dst0,pos,v);
    else if (i==1) imageStore(dst1,pos,v);
    else if (i==2) imageStore(dst2,pos,v);
    else imageStore(dst3,pos,v);
})";
    void dispatch(GLuint src,const Batch& b) const {
        int w=0,h=0;
        glUseProgram(program);
        glActiveTexture(GL_TEXTURE0);
        glBindSampler(0,0);
        glBindTexture(GL_TEXTURE_2D,src);
        for (unsigned i=0;i<b.count;++i) {
            w=std::max(w,b.rect[i][2]);
            h=std::max(h,std::abs(b.rect[i][3]));
            glBindImageTexture(i,b.tex[i],0,GL_FALSE,0,GL_WRITE_ONLY,GL_RGBA8);
        }
        glUniform4iv(location,GLsizei(b.count),&b.rect[0][0]);
        // La misma textura pudo ser leída por el lote anterior. Dejar la
        // dependencia en la GPU sin sincronizar el hilo con glFinish.
        glMemoryBarrier(GL_SHADER_IMAGE_ACCESS_BARRIER_BIT);
        glDispatchCompute((w+7)/8,(h+7)/8,b.count);
        glMemoryBarrier(GL_TEXTURE_FETCH_BARRIER_BIT|GL_FRAMEBUFFER_BARRIER_BIT|
                        GL_TEXTURE_UPDATE_BARRIER_BIT|GL_SHADER_IMAGE_ACCESS_BARRIER_BIT);
        for (unsigned i=0;i<b.count;++i)
            glBindImageTexture(i,0,0,GL_FALSE,0,GL_WRITE_ONLY,GL_RGBA8);
    }
    void destroy() {
        if (program) {
            GLint current=0;
            glGetIntegerv(GL_CURRENT_PROGRAM,&current);
            if (GLuint(current)==program) glUseProgram(0);
            glDeleteProgram(program);
        }
        program=0;
        location=-1;
    }
    // Prueba al inicio, en el contexto propio del port. La ruta normal no
    // lee píxeles. Si una unidad de imagen ya está en uso se deja intacta.
    bool probe() const {
        for (unsigned i=0;i<4;++i) {
            GLint busy=0;
            glGetIntegeri_v(GL_IMAGE_BINDING_NAME,i,&busy);
            if (busy) return false;
        }
        GLint saved[8]{};
        glGetIntegerv(GL_CURRENT_PROGRAM,saved);
        glGetIntegerv(GL_ACTIVE_TEXTURE,saved+1);
        glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING,saved+2);
        glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,saved+3);
        glActiveTexture(GL_TEXTURE0);
        glGetIntegerv(GL_TEXTURE_BINDING_2D,saved+4);
        glGetIntegerv(GL_SAMPLER_BINDING,saved+5);
        glGetIntegerv(GL_PACK_ALIGNMENT,saved+6);
        glGetIntegerv(GL_UNPACK_ALIGNMENT,saved+7);
        glPixelStorei(GL_PACK_ALIGNMENT,1);
        glPixelStorei(GL_UNPACK_ALIGNMENT,1);
        GLuint tex[5]{},fb=0;
        glGenTextures(5,tex);
        glGenFramebuffers(1,&fb);
        uint8_t pixels[17][24][4]{},read[11][13][4]{};
        for (int y=0;y<17;++y) for (int x=0;x<24;++x) {
            auto* v=pixels[y][x];
            v[0]=x; v[1]=y; v[2]=uint8_t(x*y+63); v[3]=uint8_t(x+7*y);
        }
        for (unsigned i=0;i<=4;++i) {
            glBindTexture(GL_TEXTURE_2D,tex[i]);
            glTexStorage2D(GL_TEXTURE_2D,1,GL_RGBA8,i?13:24,i?11:17);
            if (!i) glTexSubImage2D(GL_TEXTURE_2D,0,0,0,24,17,GL_RGBA,GL_UNSIGNED_BYTE,pixels);
        }
        glBindFramebuffer(GL_FRAMEBUFFER,fb);
        bool ok=fb!=0;
        for (unsigned n=1;n<=4 && ok;++n) {
            Batch b;
            for (unsigned i=0;i<n;++i)
                ok&=b.add(tex[0],tex[i+1],n+i,16-int(i),13,11,(n+i)%2);
            if (!ok) break;
            glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,tex[0],0);
            dispatch(tex[0],b);
            for (unsigned j=0;j<n && ok;++j) {
                glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,tex[j+1],0);
                if (glCheckFramebufferStatus(GL_FRAMEBUFFER)!=GL_FRAMEBUFFER_COMPLETE) { ok=false; break; }
                glReadPixels(0,0,13,11,GL_RGBA,GL_UNSIGNED_BYTE,read);
                for (int y=0;y<11 && ok;++y) for (int x=0;x<13;++x) {
                    const auto* v=pixels[16-j-y][x+n+j];
                    const auto* out=read[y][x];
                    if (std::memcmp(out,v,3) || out[3]!=((n+j)%2 ? 255:v[3])) { ok=false; break; }
                }
            }
        }
        glBindFramebuffer(GL_READ_FRAMEBUFFER,saved[2]);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER,saved[3]);
        glUseProgram(saved[0]);
        glBindTexture(GL_TEXTURE_2D,saved[4]);
        glBindSampler(0,saved[5]);
        glActiveTexture(saved[1]);
        glPixelStorei(GL_PACK_ALIGNMENT,saved[6]);
        glPixelStorei(GL_UNPACK_ALIGNMENT,saved[7]);
        glDeleteFramebuffers(1,&fb);
        glDeleteTextures(5,tex);
        return glGetError()==GL_NO_ERROR && ok;
    }
    bool init() {
        GLint n=0;
        glGetIntegerv(GL_MAX_COMPUTE_IMAGE_UNIFORMS,&n);
        if (n<4) return false;
        glGetIntegerv(GL_MAX_IMAGE_UNITS,&n);
        if (n<4) return false;
        GLuint sh=glCreateShader(GL_COMPUTE_SHADER);
        if (!sh) return false;
        glShaderSource(sh,1,&shader,nullptr);
        glCompileShader(sh);
        GLint ok=0;
        glGetShaderiv(sh,GL_COMPILE_STATUS,&ok);
        if (ok) program=glCreateProgram();
        if (program) {
            glAttachShader(program,sh);
            glLinkProgram(program);
            glGetProgramiv(program,GL_LINK_STATUS,&ok);
        }
        glDeleteShader(sh);
        if (ok && program) {
            location=glGetUniformLocation(program,"rect[0]");
            if (location>=0 && probe()) return true;
        }
        destroy();
        return false;
    }
};
} // namespace ss_cs
