#pragma once
#include <GLES3/gl32.h>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <initializer_list>

namespace ss_xfb {
// El hilo GLES conserva la vista hasta el siguiente execute, incluso si
// cambia la ventana de medición mientras la pantalla repite la imagen.
struct View {
    GLuint tex=0, fbo=0;
    int x=0,y=0,w=0,h=0;
};
inline View view;
struct Counts {
    unsigned frames=0, displays=0, eligible=0, direct=0, restored=0;
    uint64_t render=0, batches=0, indices=0;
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
    const char* v=std::getenv("TUNA_SS_XFB");
    if (!v || (std::strcmp(v,"1") && std::strcmp(v,"2"))) return 0;
    if (*v=='2') {
        for (auto key:{"TUNA_SS_PACK24","TUNA_SS_REGION","TUNA_SS_VBO","TUNA_SS_Z2",
                       "TUNA_SS_REGISTRO","TUNA_SS_POSTFX","TUNA_SS_PRESENTA",
                       "TUNA_SS_FETCH","TUNA_SS_FILA","TUNA_SS_POST"}) {
            const char* other=std::getenv(key);
            if (other && !std::strcmp(other,"2")) return 0;
        }
    }
    return unsigned(*v-'0');
}

// La textura EFB es RGBA8 con filtro lineal. Limitar la huella del filtro
// al rectángulo visible evita mezclar filas de trabajo fuera del XFB.
inline GLuint program=0;
inline GLint flip=-1,rect=-1;
inline bool init(GLuint vertex) {
    const char* fragment=R"(#version 300 es
precision highp float;
in vec2 uv;
uniform sampler2D tex;
uniform vec4 rect;
out vec4 o;
void main(){
    vec2 px=rect.xy+clamp(uv*rect.zw,vec2(0.5),rect.zw-0.5);
    o=vec4(texture(tex,px/vec2(textureSize(tex,0))).rgb,1.0);
})";
    GLuint fs=glCreateShader(GL_FRAGMENT_SHADER);
    if (!fs) return false;
    glShaderSource(fs,1,&fragment,nullptr);
    glCompileShader(fs);
    GLint ok=0;
    glGetShaderiv(fs,GL_COMPILE_STATUS,&ok);
    GLuint p=ok ? glCreateProgram() : 0;
    if (p) {
        glAttachShader(p,vertex);
        glAttachShader(p,fs);
        glLinkProgram(p);
        glGetProgramiv(p,GL_LINK_STATUS,&ok);
    }
    glDeleteShader(fs);
    if (!p || !ok) {
        if (p) glDeleteProgram(p);
        return false;
    }
    flip=glGetUniformLocation(p,"flip");
    rect=glGetUniformLocation(p,"rect");
    GLint tex=glGetUniformLocation(p,"tex");
    if (flip<0 || rect<0 || tex<0) {
        glDeleteProgram(p);
        return false;
    }
    glUseProgram(p);
    glUniform1i(tex,0);
    program=p;
    return true;
}
inline void bind(bool invert) {
    glUseProgram(program);
    glUniform1f(flip,invert ? 1.f : 0.f);
    glUniform4f(rect,float(view.x),float(view.y),float(view.w),float(view.h));
    glBindSampler(0,0);
}
}
