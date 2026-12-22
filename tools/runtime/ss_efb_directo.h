#pragma once
#include <GLES3/gl32.h>
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <string>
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
    color=c;
#else
    highp vec4 c=color;
#endif
    if (origin.z!=0) c.a=1.0;
#ifdef PAIR
    if (all(lessThan(p,sizes.xy))) imageStore(dst,p,c);
    if (all(lessThan(p,sizes.zw))) imageStore(dst2,p,c);
#else
    imageStore(dst,p,c);
#endif
}
)glsl";

struct Program {
    GLuint id=0;
    GLint origin=-1,sizes=-1;
    void destroy() {
        if (id) glDeleteProgram(id);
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
        glColorMask(GL_FALSE,GL_FALSE,GL_FALSE,GL_FALSE);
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
    }

    // Solo al arrancar, con texturas temporales. Validar los cuatro canales,
    // la inversión de Y, el origen desplazado y la conservación de la fuente.
    bool verify(GLuint vao,bool pair) const {
        if (!vao || origin<0 || (pair && sizes<0)) return false;
        for (GLenum k:{GL_PIXEL_PACK_BUFFER_BINDING,GL_PIXEL_UNPACK_BUFFER_BINDING,
                        GL_PACK_ROW_LENGTH,GL_PACK_SKIP_ROWS,GL_PACK_SKIP_PIXELS,
                        GL_UNPACK_ROW_LENGTH,GL_UNPACK_SKIP_ROWS,GL_UNPACK_SKIP_PIXELS}) {
            GLint val=0;
            glGetIntegerv(k,&val);
            if (val) return false;
        }
        for (unsigned j=0;j<1+unsigned(pair);++j) {
            GLint val=0;
            glGetIntegeri_v(GL_IMAGE_BINDING_NAME,j,&val);
            if (val) return false;
        }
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
        const unsigned n=pair ? 3 : 2;
        glGenTextures(n,tex);
        glGenFramebuffers(n,fb);
        constexpr int widths[]={24,17,9},heights[]={20,16,7};
        GLubyte data[24*20*4],out[sizeof(data)]{};
        for (unsigned i=0;i<24*20;++i) {
            data[i*4]=GLubyte(i);
            data[i*4+1]=GLubyte(i*31+9);
            data[i*4+2]=GLubyte(173-i);
            data[i*4+3]=GLubyte(i*73+11);
        }
        bool ok=true;
        for (unsigned i=0;i<n && ok;++i) {
            if (!tex[i] || !fb[i]) { ok=false; break; }
            glBindTexture(GL_TEXTURE_2D,tex[i]);
            glTexStorage2D(GL_TEXTURE_2D,1,GL_RGBA8,widths[i],heights[i]);
            glTexSubImage2D(GL_TEXTURE_2D,0,0,0,widths[i],heights[i],GL_RGBA,GL_UNSIGNED_BYTE,i ? out:data);
            glBindFramebuffer(GL_FRAMEBUFFER,fb[i]);
            glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,tex[i],0);
            ok=glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE;
        }
        glBindTexture(GL_TEXTURE_2D,GLuint(bound));
        for (int opaque=0;ok && opaque<2;++opaque) {
            glBindFramebuffer(GL_FRAMEBUFFER,fb[0]);
            draw(vao,3,17,bool(opaque),{tex[1],1,17,16},pair ? Dest{tex[2],100,9,7}:Dest{});
            glReadPixels(0,0,24,20,GL_RGBA,GL_UNSIGNED_BYTE,out);
            ok=!std::memcmp(data,out,sizeof(data));
            for (unsigned i=1;i<n && ok;++i) {
                glBindFramebuffer(GL_FRAMEBUFFER,fb[i]);
                glReadPixels(0,0,widths[i],heights[i],GL_RGBA,GL_UNSIGNED_BYTE,out);
                for (int y=0;ok && y<heights[i];++y) for (int x=0;x<widths[i];++x) {
                    const auto* src=&data[4*((17-y)*24+3+x)];
                    const auto* dst=&out[4*(y*widths[i]+x)];
                    if (std::memcmp(src,dst,3) || dst[3]!=(opaque ? 255:src[3])) { ok=false; break; }
                }
            }
        }
        glBindFramebuffer(GL_READ_FRAMEBUFFER,GLuint(read));
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER,GLuint(write));
        glUseProgram(GLuint(program));
        glBindVertexArray(GLuint(vertex));
        glViewport(v[0],v[1],v[2],v[3]);
        glColorMask(mask[0],mask[1],mask[2],mask[3]);
        for (int i=0;i<5;++i) if (on[i]) glEnable(flags[i]); else glDisable(flags[i]);
        glPixelStorei(GL_PACK_ALIGNMENT,pack);
        glPixelStorei(GL_UNPACK_ALIGNMENT,unpack);
        glDeleteFramebuffers(n,fb);
        glDeleteTextures(n,tex);
        return glGetError()==GL_NO_ERROR && ok;
    }
    template<class Compile,class Link>
    bool init(bool pair,bool arm,GLuint vao,const char* vs,Compile compile,Link link) {
        std::string src="#version 320 es\n";
        src+=arm ? "#extension GL_ARM_shader_framebuffer_fetch : require\n#define DIRECT_ARM 1\n" :
                   "#extension GL_EXT_shader_framebuffer_fetch : require\n";
        if (pair) src+="#define PAIR 1\n";
        src+=fragment;
        GLuint v=compile(GL_VERTEX_SHADER,vs),f=compile(GL_FRAGMENT_SHADER,src);
        id=v && f ? link(v,f) : 0;
        if (v) glDeleteShader(v);
        if (f) glDeleteShader(f);
        if (!id) return false;
        origin=glGetUniformLocation(id,"origin");
        if (pair) sizes=glGetUniformLocation(id,"sizes");
        if (verify(vao,pair)) return true;
        destroy();
        return false;
    }
};
struct Pipeline {
    Program one,two;
    void destroy() { two.destroy(); one.destroy(); }
    template<class Compile,class Link>
    bool init(const char* api,GLuint vao,const char* vs,Compile compile,Link link) {
        destroy();
        GLint images=0,units=0,outputs=0;
        glGetIntegerv(GL_MAX_FRAGMENT_IMAGE_UNIFORMS,&images);
        glGetIntegerv(GL_MAX_IMAGE_UNITS,&units);
        glGetIntegerv(GL_MAX_COMBINED_SHADER_OUTPUT_RESOURCES,&outputs);
        const bool arm=!std::strcmp(api,"ARM");
        const int n=std::min({images,units,outputs-1});
        if (n>0 && (arm || !std::strcmp(api,"EXT")) && one.init(false,arm,vao,vs,compile,link)) {
            if (n>=2) two.init(true,arm,vao,vs,compile,link);
        }
        port_log("[ss-directo-inicio] api=%s imagenes=%d prueba=%u par=%u",
                 api,images,unsigned(bool(one.id)),unsigned(bool(two.id)));
        return bool(one.id);
    }
};
} // namespace ss_directo
