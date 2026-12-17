// Ejecutar con scripts/test_gles.sh. El shader se extrae del renderer generado.
#include <EGL/egl.h>
#include <GLES3/gl32.h>
#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include "gl_shadergen.h"
#include "ss_record.h"
#include "shader.inc"

static GLuint shader(GLenum type, const char* code) {
    GLuint s = glCreateShader(type);
    glShaderSource(s, 1, &code, nullptr);
    glCompileShader(s);
    GLint ok;
    glGetShaderiv(s, GL_COMPILE_STATUS, &ok);
    if (!ok) {
        char msg[4096];
        glGetShaderInfoLog(s, sizeof(msg), nullptr, msg);
        puts(msg);
        std::exit(2);
    }
    return s;
}

using Pixel = std::array<GLubyte, 4>;
static Pixel sample(GLint mode, int channel) {
    glUniform1i(mode, channel);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
    Pixel result{};
    glReadPixels(0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, result.data());
    assert(glGetError() == GL_NO_ERROR);
    return result;
}

// Reproduce el paso RGB8 entre la copia de Z y la lectura A8, sin datos del juego.
static void testDof(GLuint colorTexture) {
    uint32_t bp[256]{}, xf[256]{};
    bp[0x28] = 0x3cb3c0;  // textura 0
    bp[0xc0] = 0x08ffff;  // TEV negro
    bp[0xc1] = 0x08fff0;
    bp[0xf1] = 5u << 20;  // niebla lineal ortográfica
    bp[0xf3] = 0x3f0000;
    bp[0xf5] = 10;         // Z24 reemplaza la profundidad del polígono
    bp[0xf6] = 4;
    bp[0xf7] = 14;
    xf[0x3f] = 1;
    auto key = [&](unsigned mode, unsigned pf) {
        bp[0x41] = mode;
        bp[0x43] = pf;
        return gpu::makeShaderUid(bp, xf, 0, false);
    };
    const auto uid = key(0x712e, 0);
    assert(uid.logicOr8 && !key(0x712c, 0).logicOr8 && !key(0x712f, 0).logicOr8);
    assert(!key(0x7124, 0).logicOr8 && !key(0x712e, 1).logicOr8 && !key(0x612e, 0).logicOr8);
    assert(!(key(0x712c, 0) == uid));
    const char* vs = R"(#version 320 es
precision highp float;
flat out highp uint v_pix;
out vec3 v_tex0;
out float v_gxz;
void main() {
    vec2 xy = vec2(gl_VertexID & 1, gl_VertexID >> 1);
    gl_Position = vec4(2.0 * xy - 1.0, 0.0, 1.0);
    v_pix = 0u;
    v_tex0 = vec3(0.5, 0.5, 1.0);
    v_gxz = 0.0;
}
)";
    GLuint prog = glCreateProgram();
    glAttachShader(prog, shader(GL_VERTEX_SHADER, vs));
    glAttachShader(prog, shader(GL_FRAGMENT_SHADER, gpu::genFragmentShader(uid).c_str()));
    glLinkProgram(prog);
    GLint ok;
    glGetProgramiv(prog, GL_LINK_STATUS, &ok);
    assert(ok);
    glUseProgram(prog);
    GLfloat states[31][4]{};
    states[9][2] = 62.0f / 255.0f;
    states[10][0] = 1.0f;
    GLuint buf, dst;
    glGenBuffers(1, &buf);
    glBindBuffer(GL_SHADER_STORAGE_BUFFER, buf);
    glBufferData(GL_SHADER_STORAGE_BUFFER, sizeof(states), states, GL_STATIC_DRAW);
    glBindBufferBase(GL_SHADER_STORAGE_BUFFER, 2, buf);
    glActiveTexture(GL_TEXTURE12);
    glGenTextures(1, &dst);
    glBindTexture(GL_TEXTURE_2D, dst);
    glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, 1, 1);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_FALSE);
    for (int z : {0, 128, 255}) {
        glClearColor(0xa3 / 255.f, 0x55 / 255.f, 0xc1 / 255.f, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        glActiveTexture(GL_TEXTURE12);
        glCopyTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 0, 0, 1, 1);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, colorTexture);
        const Pixel zrgb = {GLubyte(z), 0, 0, 255};
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, zrgb.data());
        const auto result = sample(-1, 0);
        const int mask = z == 0 ? 0 : z == 128 ? 31 : 62;
        assert(result[0] == 0xa3 && result[1] == 0x55 && result[2] == (0xc1 | mask));
    }
    puts("OK: OR RGB8 conserva el color y la máscara responde a tres profundidades");
}

// El mismo piso y la misma cámara. Movemos solo el borde que queda fuera
// de la imagen. Con Z/W interpolado por segunda vez se vuelve blanco.
static void testFloor(bool dataTextures, bool direct=false) {
    gpu::gVsDataTextures = dataTextures;
    gpu::ShaderUid uid{};
    uid.fogSel = 4;  // perspectiva lineal
    uid.alphaFunc = 0x3f;
    uid.numTevStages = 1;
    uid.tevColor[0] = 0x08ffff;  // negro
    uid.tevAlpha[0] = 0x08fff0;
    GLuint prog = glCreateProgram();
    glAttachShader(prog, shader(GL_VERTEX_SHADER, gpu::genVertexShader(uid).c_str()));
    glAttachShader(prog, shader(GL_FRAGMENT_SHADER, gpu::genFragmentShader(uid).c_str()));
    glLinkProgram(prog);
    GLint ok;
    glGetProgramiv(prog, GL_LINK_STATUS, &ok);
    assert(ok);
    glUseProgram(prog);

    // y = -1, W = -z, Z de ventana = 1 - 1/W. Niebla blanca de W=2 a W=6.
    struct State {
        gpu::LightState light;
        gpu::ProjState proj;
        gpu::PixelState pix;
    } s{};
    s.proj.proj[0][0] = s.proj.proj[1][1] = 1;
    s.proj.proj[2][3] = s.proj.proj[3][2] = -1;
    s.proj.depthParams[0] = s.proj.depthParams[1] = 16777215;
    std::fill_n(s.pix.fogColor, 3, 1.f);
    s.pix.fogParams[0] = 0.25f;
    s.pix.fogParams[1] = 0.5f;
    s.pix.fogParams[2] = 16777215;
    const float rows[][4] = {{1,0,0,0}, {0,1,0,0}, {0,0,1,0}};
    // El registro cero no tiene proyección. Exigir registro 1 tanto con
    // desplazamiento 3 como con el uniforme que evita leer la tabla.
    uint32_t rec[2*gpu::kRecWords]{}, ordinals[6]{0,0,0,1,1,1};
    const GLint loc=glGetUniformLocation(prog,"u_firstOrdinal");
    assert(loc>=0);
    glUniform1ui(loc,direct ? (ss_record::direct | 1u) : 3u);
    rec[gpu::kRecWords+gpu::kRecProj] = offsetof(State, proj) / 16;
    rec[gpu::kRecWords+gpu::kRecPixel] = offsetof(State, pix) / 16;
    gpu::EyeBlock eye{};
    auto bind = [](GLenum target, GLuint index, const auto& data) {
        GLuint buffer;
        glGenBuffers(1, &buffer);
        glBindBuffer(target, buffer);
        glBufferData(target, sizeof(data), &data, GL_STATIC_DRAW);
        glBindBufferBase(target, index, buffer);
    };
    bind(GL_SHADER_STORAGE_BUFFER, 2, s);
    if (dataTextures) {
        // Ruta del vertex shader en la Mali-G31. Los datos caben en una fila.
        auto upload = [](int unit, GLenum fmt, const auto& data) {
            const bool rgba = fmt == GL_RGBA32F;
            GLuint tex;
            glGenTextures(1, &tex);
            glActiveTexture(GL_TEXTURE0 + unit);
            glBindTexture(GL_TEXTURE_2D, tex);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
            glTexImage2D(GL_TEXTURE_2D, 0, fmt, sizeof(data) / (rgba ? 16 : 4), 1, 0,
                         rgba ? GL_RGBA : GL_RED_INTEGER, rgba ? GL_FLOAT : GL_UNSIGNED_INT, &data);
        };
        upload(8, GL_RGBA32F, rows);
        upload(9, GL_R32UI, rec);
        upload(10, GL_RGBA32F, s);
        upload(11, GL_R32UI, ordinals);
    } else {
        bind(GL_SHADER_STORAGE_BUFFER, 0, rows);
        bind(GL_SHADER_STORAGE_BUFFER, 1, rec);
        bind(GL_SHADER_STORAGE_BUFFER, 3, ordinals);
    }
    bind(GL_UNIFORM_BUFFER, 2, eye);
    GLuint vbo;
    glGenBuffers(1, &vbo);
    glBindBuffer(GL_ARRAY_BUFFER, vbo);
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, 0, nullptr);
    glClearColor(1, 0, 1, 1);
    int worst = 0;
    for (float w : {-0.5f, -0.01f, 0.f, 0.01f, 0.5f, 1.f}) {
        const float floor[][3] = {{-12,-1,-w}, {12,-1,-w}, {0,-1,-8}};
        glBufferData(GL_ARRAY_BUFFER, sizeof(floor), floor, GL_STREAM_DRAW);
        // Centrar en el único píxel del FBO tres muestras a W=4/3, 4 y 20/3.
        for (int y : {2, 7, 8}) {
            glViewport(0, -y, 1, 20);
            glClear(GL_COLOR_BUFFER_BIT);
            glDrawArrays(GL_TRIANGLES, 0, 3);
            Pixel out{};
            glReadPixels(0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, out.data());
            assert(glGetError() == GL_NO_ERROR);
            const int expected = y == 2 ? 0 : y == 7 ? 128 : 255;
            for (int i = 0; i < 3; ++i)
                worst = std::max(worst, std::abs(out[i] - expected));
            if (std::abs(out[0] - expected) > 1)
                std::fprintf(stderr, "W=%g fila=%d niebla=%d esperada=%d\n", w, y, out[0], expected);
        }
    }
    assert(worst <= 1);
    printf("OK: niebla del suelo (%s) en 18 muestras, error máximo %d/255\n",
           direct ? "registro directo" : dataTextures ? "texelFetch" : "SSBO", worst);
}

int main() {
    EGLDisplay display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    assert(eglInitialize(display, nullptr, nullptr));
    EGLConfig config;
    EGLint n, attrs[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT, EGL_NONE};
    assert(eglChooseConfig(display, attrs, &config, 1, &n) && n);
    EGLint options[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
    auto ctx = eglCreateContext(display, config, EGL_NO_CONTEXT, options);
    assert(eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, ctx));
    puts(reinterpret_cast<const char*>(glGetString(GL_VERSION)));

    GLuint p = glCreateProgram();
    glAttachShader(p, shader(GL_VERTEX_SHADER, kCopyVs));
    glAttachShader(p, shader(GL_FRAGMENT_SHADER, kCopyFs));
    glLinkProgram(p);
    GLint ok;
    glGetProgramiv(p, GL_LINK_STATUS, &ok);
    assert(ok);
    glUseProgram(p);
    const GLint mode = glGetUniformLocation(p, "u_mode");
    const GLint depth = glGetUniformLocation(p, "u_depth_copy");
    assert(mode >= 0 && depth >= 0);
    glUniform4f(glGetUniformLocation(p, "u_rect"), 0, 0, 1, 1);

    GLuint t[3], f;
    glGenTextures(3, t);
    glGenFramebuffers(1, &f);
    glBindFramebuffer(GL_FRAMEBUFFER, f);
    glBindTexture(GL_TEXTURE_2D, t[2]);
    glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, 1, 1);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, t[2], 0);
    glBindTexture(GL_TEXTURE_2D, t[0]);
    glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, 1, 1);
    const Pixel color = {12, 34, 56, 78};
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, color.data());
    glActiveTexture(GL_TEXTURE1);
    glBindTexture(GL_TEXTURE_2D, t[1]);
    glTexStorage2D(GL_TEXTURE_2D, 1, GL_DEPTH24_STENCIL8, 1, 1);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glViewport(0, 0, 1, 1);
    glUniform1i(depth, 1);
    int maxError = 0;
    for (int z : {0, 1, 0x123456, 0x7fffff, 0x800001, 0xf0aa33, 0xffffff}) {
        const GLuint raw = static_cast<GLuint>(z) << 8;
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 1, 1, GL_DEPTH_STENCIL, GL_UNSIGNED_INT_24_8, &raw);
        const auto [h, m, l, alpha] = sample(mode, 0);
        const int packed = (h << 16) | (m << 8) | l;
        // La conversión normalizada de D24 a float puede redondear un bit bajo.
        maxError = std::max(maxError, std::abs(packed - z));
        assert(alpha == 255 && maxError <= 1);
        assert(sample(mode, 4) == Pixel({h,h,h,h}));
        assert(sample(mode, 7) == Pixel({m,m,m,m}));
        assert(sample(mode, 8) == Pixel({l,l,l,l}));
        assert(sample(mode, 9) == Pixel({m,m,m,h}));
        assert(sample(mode, 10) == Pixel({l,l,l,m}));
    }
    glUniform1i(depth, 0);
    assert(sample(mode, 0) == color);
    glUniform1i(glGetUniformLocation(p, "u_alpha_one"), 1);
    assert(sample(mode, 0) == Pixel({12,34,56,255}));
    printf("OK: 42 muestras Z, error máximo %d/16777215 y dos copias de color\n", maxError);
    testDof(t[0]);
    testFloor(false);
    testFloor(true);
    if (ss_record::mode()) testFloor(true,true);
}
