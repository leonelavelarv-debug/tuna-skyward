#pragma once
#include <GLES3/gl32.h>
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>
#include "port/port.h"

// Paso 6. El único adjunto de color sigue siendo el EFB. Los destinos
// RGBA8 se escriben como imágenes, nunca como adjuntos de ese framebuffer.
namespace ss_directo {
struct Dest {
    GLuint tex=0;
    unsigned key=0; // dirección GX en unidades de 32 bytes
    int w=0,h=0;
    unsigned end() const { return key+unsigned((w+3)/4)*unsigned((h+3)/4)*2u; }
};
inline bool independent(const Dest& a,const Dest& b) {
    return a.tex && b.tex && a.tex!=b.tex && a.key && b.key &&
        a.end()<=0x1000000 && b.end()<=0x1000000 && (a.end()<=b.key || b.end()<=a.key);
}

inline constexpr const char* fragment=R"glsl(
precision highp float;
precision highp int;
#ifdef DIRECT_ARM
layout(location=0) out highp vec4 color;
#else
layout(location=0) inout highp vec4 color;
#endif
layout(rgba8,binding=0) uniform writeonly highp image2D dst;
#ifdef PAIR
layout(rgba8,binding=1) uniform writeonly highp image2D dst2;
uniform highp ivec4 sizes;
#endif
uniform highp ivec3 origin;
void main() {
    ivec2 q=ivec2(gl_FragCoord.xy);
    ivec2 p=ivec2(q.x-origin.x,origin.y-q.y);
#ifdef DIRECT_ARM
    highp vec4 c=gl_LastFragColorARM;
#else
    highp vec4 c=color;
#endif
#ifdef DIRECT_COLOR
    // El EFB tiene almacenamiento RGBA8. Reconstruir los cuatro bytes
    // antes de aplicar la regla de alfa exclusiva de la copia GX.
    c=floor(clamp(c,0.0,1.0)*255.0+0.5)*(1.0/255.0);
#endif
    color=c;
    if (origin.z!=0) c.a=1.0;
#ifdef PAIR
    if (all(lessThan(p,sizes.xy))) imageStore(dst,p,c);
    if (all(lessThan(p,sizes.zw))) imageStore(dst2,p,c);
#else
    imageStore(dst,p,c);
#endif
}
)glsl";

// Consultar y registrar los errores solo al arrancar. Un error pendiente
// de otra fase no debe confundirse con el resultado del dibujo de prueba.
inline bool errors(const char* stage,unsigned outputs,const char* path,bool previous=false) {
    for (unsigned i=0;i<16;++i) {
        const GLenum e=glGetError();
        if (e==GL_NO_ERROR) return !i || previous;
        port_log("[ss-directo61] etapa=%s salidas=%u variante=%s gl=0x%04x",
                 stage,outputs,path,unsigned(e));
        if (e==GL_OUT_OF_MEMORY || e==GL_CONTEXT_LOST) return false;
    }
    return false;
}

struct Program {
    GLuint id=0;
    GLint origin=-1,sizes=-1;
    bool withColor=false;
    const char* kind() const { return withColor ? "color":"mascara"; }
    void destroy() {
        if (id) {
            GLint current=0;
            glGetIntegerv(GL_CURRENT_PROGRAM,&current);
            if (GLuint(current)==id) glUseProgram(0);
            glDeleteProgram(id);
        }
        *this={};
    }
    // El llamador asegura el EFB actual y olvida su caché de estado tras el envío.
    void draw(GLuint vao,int x,int top,bool opaque,Dest a,Dest b={}) const {
        const int h=std::max(a.h,b.h);
        glViewport(x,top+1-h,std::max(a.w,b.w),h);
        glDisable(GL_SCISSOR_TEST);
        glDisable(GL_BLEND);
        glDisable(GL_CULL_FACE);
        glDisable(GL_DEPTH_TEST);
        glDisable(GL_STENCIL_TEST);
        const bool restore=withColor && glIsEnabled(GL_DITHER);
        if (restore) glDisable(GL_DITHER);
        glColorMask(withColor,withColor,withColor,withColor);
        glUseProgram(id);
        glBindVertexArray(vao);
        glUniform3i(origin,x,top,opaque ? 1:0);
        glBindImageTexture(0,a.tex,0,GL_FALSE,0,GL_WRITE_ONLY,GL_RGBA8);
        if (b.tex) {
            glUniform4i(sizes,a.w,a.h,b.w,b.h);
            glBindImageTexture(1,b.tex,0,GL_FALSE,0,GL_WRITE_ONLY,GL_RGBA8);
        }
        // Proteger lecturas previas del destino y hacer visible la nueva copia
        // para muestreo, posterior reutilización del FBO y actualización GL.
        glMemoryBarrier(GL_SHADER_IMAGE_ACCESS_BARRIER_BIT);
        glDrawArrays(GL_TRIANGLE_STRIP,0,4);
        glMemoryBarrier(GL_TEXTURE_FETCH_BARRIER_BIT|GL_FRAMEBUFFER_BARRIER_BIT|
                        GL_TEXTURE_UPDATE_BARRIER_BIT|GL_SHADER_IMAGE_ACCESS_BARRIER_BIT);
        glBindImageTexture(0,0,0,GL_FALSE,0,GL_WRITE_ONLY,GL_RGBA8);
        if (b.tex) glBindImageTexture(1,0,0,GL_FALSE,0,GL_WRITE_ONLY,GL_RGBA8);
        glColorMask(GL_TRUE,GL_TRUE,GL_TRUE,GL_TRUE);
        if (restore) glEnable(GL_DITHER);
    }

    // Solo al arrancar, con texturas temporales. Validar los cuatro canales,
    // la inversión de Y, el origen desplazado y la conservación de la fuente.
    bool verify(GLuint vao,bool pair,bool& retry) const {
        const unsigned outputs=pair ? 2 : 1;
        if (!vao || origin<0 || (pair && sizes<0)) {
            port_log("[ss-directo61] etapa=uniformes salidas=%u variante=%s vao=%u origen=%d tamanos=%d",
                     outputs,kind(),unsigned(vao),origin,sizes);
            return false;
        }
        for (GLenum k:{GL_PIXEL_PACK_BUFFER_BINDING,GL_PIXEL_UNPACK_BUFFER_BINDING,
                        GL_PACK_ROW_LENGTH,GL_PACK_SKIP_ROWS,GL_PACK_SKIP_PIXELS,
                        GL_UNPACK_ROW_LENGTH,GL_UNPACK_SKIP_ROWS,GL_UNPACK_SKIP_PIXELS}) {
            GLint val=0;
            glGetIntegerv(k,&val);
            if (val) {
                port_log("[ss-directo61] etapa=transferencia salidas=%u variante=%s parametro=0x%04x valor=%d",
                         outputs,kind(),unsigned(k),val);
                return false;
            }
        }
        for (unsigned j=0;j<outputs;++j) {
            GLint val=0;
            glGetIntegeri_v(GL_IMAGE_BINDING_NAME,j,&val);
            if (val) {
                port_log("[ss-directo61] etapa=ocupada salidas=%u variante=%s unidad=%u objeto=%d",
                         outputs,kind(),j,val);
                return false;
            }
        }
        if (!errors("estado",outputs,kind())) return false;
        GLint v[4],read,write,program,vertex,bound,pack,unpack;
        glGetIntegerv(GL_VIEWPORT,v);
        glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING,&read);
        glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&write);
        glGetIntegerv(GL_CURRENT_PROGRAM,&program);
        glGetIntegerv(GL_VERTEX_ARRAY_BINDING,&vertex);
        glGetIntegerv(GL_TEXTURE_BINDING_2D,&bound);
        glGetIntegerv(GL_PACK_ALIGNMENT,&pack);
        glGetIntegerv(GL_UNPACK_ALIGNMENT,&unpack);
        glPixelStorei(GL_PACK_ALIGNMENT,1);
        glPixelStorei(GL_UNPACK_ALIGNMENT,1);
        const GLenum flags[]={GL_SCISSOR_TEST,GL_BLEND,GL_CULL_FACE,GL_DEPTH_TEST,GL_STENCIL_TEST};
        GLboolean mask[4],on[5];
        glGetBooleanv(GL_COLOR_WRITEMASK,mask);
        for (int i=0;i<5;++i) on[i]=glIsEnabled(flags[i]);
        GLuint tex[3]{},fb[3]{};
        constexpr unsigned n=3;
        glGenTextures(n,tex);
        glGenFramebuffers(n,fb);
        // Probar ambos tamaños reales con los 256 valores posibles por canal.
        // Se usa memoria del host solo durante el arranque, fuera de la pila.
        constexpr int w=160,h=96,x0=3,top=89;
        const int widths[]={w,152,42}, heights[]={h,85,76};
        std::vector<GLubyte> data(w*h*4),out(w*h*4);
        for (unsigned i=0;i<w*h;++i) {
            data[i*4]=GLubyte(i);
            data[i*4+1]=GLubyte(i*31+9);
            data[i*4+2]=GLubyte(173-i);
            data[i*4+3]=GLubyte(i*73+11);
        }
        bool ok=errors("reserva",outputs,kind());
        for (unsigned i=0;i<n && ok;++i) {
            if (!tex[i] || !fb[i]) {
                port_log("[ss-directo61] etapa=objetos salidas=%u variante=%s destino=%u",outputs,kind(),i);
                ok=false;
                break;
            }
            glBindTexture(GL_TEXTURE_2D,tex[i]);
            glTexStorage2D(GL_TEXTURE_2D,1,GL_RGBA8,widths[i],heights[i]);
            glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_NEAREST);
            glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_NEAREST);
            glTexSubImage2D(GL_TEXTURE_2D,0,0,0,widths[i],heights[i],GL_RGBA,GL_UNSIGNED_BYTE,
                            i ? out.data():data.data());
            glBindFramebuffer(GL_FRAMEBUFFER,fb[i]);
            glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,tex[i],0);
            const auto status=glCheckFramebufferStatus(GL_FRAMEBUFFER);
            ok=errors("texturas",outputs,kind()) && status==GL_FRAMEBUFFER_COMPLETE;
            if (!ok) port_log("[ss-directo61] etapa=fbo salidas=%u variante=%s destino=%u estado=0x%04x",
                              outputs,kind(),i,unsigned(status));
        }
        glBindTexture(GL_TEXTURE_2D,GLuint(bound));
        bool mismatch=false;
        auto compare=[&](unsigned i,int pass) {
            for (int y=0;y<heights[i];++y) for (int x=0;x<widths[i];++x) {
                const auto addr=i ? (top-y)*w+x0+x : y*w+x;
                for (int ch=0;ch<4;++ch) {
                    const unsigned expected=(i && pass && ch==3) ? 255u:data[4*addr+ch];
                    const unsigned got=out[4*(y*widths[i]+x)+ch];
                    if (got!=expected) {
                        mismatch=true;
                        port_log("[ss-directo61] etapa=%s salidas=%u variante=%s destino=%u opaco=%d x=%d y=%d canal=%d esperado=%u leido=%u",
                                 i ? "destino":"fuente",outputs,kind(),i,pass,x,y,ch,expected,got);
                        return false;
                    }
                }
            }
            return true;
        };
        for (int pass=0;ok && pass<2;++pass) {
            // La segunda pasada cambia también el RGB. Un destino de la
            // primera pasada sin sobrescribir nunca puede superar esta prueba.
            if (pass) {
                for (auto& byte:data) byte^=0xb5;
                glBindTexture(GL_TEXTURE_2D,tex[0]);
                glTexSubImage2D(GL_TEXTURE_2D,0,0,0,w,h,GL_RGBA,GL_UNSIGNED_BYTE,data.data());
                glBindTexture(GL_TEXTURE_2D,GLuint(bound));
            }
            glBindFramebuffer(GL_FRAMEBUFFER,fb[0]);
            const Dest a{tex[1],1,152,85},b{tex[2],2000,42,76};
            draw(vao,x0,top,bool(pass),a,pair ? b:Dest{});
            if (!pair) draw(vao,x0,top,bool(pass),b);
            ok=errors("dibujo",outputs,kind());
            for (unsigned i=0;ok && i<n;++i) {
                glBindFramebuffer(GL_FRAMEBUFFER,fb[i]);
                std::fill(out.begin(),out.end(),GLubyte(0x5b));
                glReadPixels(0,0,widths[i],heights[i],GL_RGBA,GL_UNSIGNED_BYTE,out.data());
                ok=errors("lectura",outputs,kind()) && compare(i,pass);
            }
        }
        glBindFramebuffer(GL_READ_FRAMEBUFFER,GLuint(read));
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER,GLuint(write));
        // El programa que estaba ligado puede haber quedado pendiente de
        // eliminación antes de esta prueba y desaparecer al cambiarlo.
        glUseProgram(program && glIsProgram(GLuint(program)) ? GLuint(program):0);
        glBindVertexArray(GLuint(vertex));
        glViewport(v[0],v[1],v[2],v[3]);
        glColorMask(mask[0],mask[1],mask[2],mask[3]);
        for (int i=0;i<5;++i) if (on[i]) glEnable(flags[i]); else glDisable(flags[i]);
        glPixelStorei(GL_PACK_ALIGNMENT,pack);
        glPixelStorei(GL_UNPACK_ALIGNMENT,unpack);
        glDeleteFramebuffers(n,fb);
        glDeleteTextures(n,tex);
        if (!errors("restaurar",outputs,kind())) return false;
        retry=mismatch;
        return ok;
    }
    template<class Compile,class Link>
    bool attempt(bool pair,bool arm,bool color,GLuint vao,const char* vs,Compile compile,Link link,bool& retry) {
        retry=false;
        withColor=color;
        const unsigned outputs=pair ? 2:1;
        std::string src="#version 320 es\n";
        src+=arm ? "#extension GL_ARM_shader_framebuffer_fetch : require\n#define DIRECT_ARM 1\n" :
                   "#extension GL_EXT_shader_framebuffer_fetch : require\n";
        if (color) src+="#define DIRECT_COLOR 1\n";
        if (pair) src+="#define PAIR 1\n";
        src+=fragment;
        GLuint v=compile(GL_VERTEX_SHADER,vs),f=compile(GL_FRAGMENT_SHADER,src);
        id=v && f ? link(v,f) : 0;
        if (v) glDeleteShader(v);
        if (f) glDeleteShader(f);
        if (!id) {
            port_log("[ss-directo61] etapa=%s salidas=%u variante=%s",v && f ? "enlace":"shader",outputs,kind());
            retry=errors("programa",outputs,kind());
            return false;
        }
        origin=glGetUniformLocation(id,"origin");
        if (pair) sizes=glGetUniformLocation(id,"sizes");
        if (errors("programa",outputs,kind()) && verify(vao,pair,retry)) {
            port_log("[ss-directo61] etapa=validada salidas=%u variante=%s",outputs,kind());
            return true;
        }
        destroy();
        return false;
    }
    template<class Compile,class Link>
    bool init(bool pair,bool arm,GLuint vao,const char* vs,Compile compile,Link link) {
        // Solo cambiar de shader si el primero no compila/enlaza o entrega
        // píxeles distintos. Los errores GL de la propia prueba la invalidan.
        bool retry=false;
        if (attempt(pair,arm,false,vao,vs,compile,link,retry)) return true;
        if (!retry || !errors("antes_color",pair ? 2u:1u,"color")) return false;
        return attempt(pair,arm,true,vao,vs,compile,link,retry);
    }
};
struct Pipeline {
    Program one,two;
    void destroy() { two.destroy(); one.destroy(); }
    template<class Compile,class Link>
    bool init(const char* api,GLuint vao,const char* vs,Compile compile,Link link) {
        destroy();
        const bool ready=errors("previo",0,"inicio",true);
        GLint images=0,units=0,outputs=0;
        glGetIntegerv(GL_MAX_FRAGMENT_IMAGE_UNIFORMS,&images);
        glGetIntegerv(GL_MAX_IMAGE_UNITS,&units);
        glGetIntegerv(GL_MAX_COMBINED_SHADER_OUTPUT_RESOURCES,&outputs);
        const bool arm=!std::strcmp(api,"ARM");
        const int n=std::min({images,units,outputs-1});
        const bool caps=errors("limites",0,"inicio") && ready && n>0 && (arm || !std::strcmp(api,"EXT"));
        if (!caps)
            port_log("[ss-directo61] etapa=capacidad api=%s imagenes=%d unidades=%d recursos=%d",api,images,units,outputs);
        if (caps && one.init(false,arm,vao,vs,compile,link)) {
            if (n>=2) two.init(true,arm,vao,vs,compile,link);
        }
        port_log("[ss-directo-inicio] api=%s imagenes=%d prueba=%u par=%u rev=61 variante=%s doble=%s",
                 api,images,unsigned(bool(one.id)),unsigned(bool(two.id)),
                 one.id ? one.kind():"ninguna",two.id ? two.kind():"ninguna");
        return bool(one.id);
    }
};
} // namespace ss_directo
