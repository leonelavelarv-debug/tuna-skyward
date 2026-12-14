// Ejecutar con scripts/test_gles.sh. El shader se extrae del renderer generado.
#include <EGL/egl.h>
#include <GLES3/gl32.h>
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdio>
#include <cstdlib>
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
}
