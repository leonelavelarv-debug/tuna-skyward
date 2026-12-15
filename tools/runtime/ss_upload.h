#pragma once
#include "ss_textures.h"
#include <GLES3/gl32.h>

namespace ss_tex {
inline void probe() {
    GLint major=0, minor=0, count=0;
    glGetIntegerv(GL_MAJOR_VERSION,&major);
    glGetIntegerv(GL_MINOR_VERSION,&minor);
    glGetIntegerv(GL_NUM_EXTENSIONS,&count);
    bool ok = major>3 || (major==3 && minor>=2);
    for (GLint i=0; i<count && !ok; ++i) {
        const auto* s=reinterpret_cast<const char*>(glGetStringi(GL_EXTENSIONS,i));
        ok = s && !std::strcmp(s,"GL_KHR_texture_compression_astc_ldr");
    }
    astc.store(ok,std::memory_order_relaxed);
    std::fprintf(stderr,"[ss-tex] ASTC 4x4 %s\n",ok ? "disponible":"inactivo");
}

// Una imagen GX es inmutable y tiene su propio nombre GL. Por eso el
// swizzle de intensidad nunca afecta a una copia del EFB u otra imagen.
template<class Image>
void upload(const Image& img) {
    const unsigned code=img.ssCodec;
    const auto* px=reinterpret_cast<const uint8_t*>(img.rgba.data());
    unsigned w=img.width, h=img.height;
    if (code==R8 || code==RG8) {
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_SWIZZLE_G,GL_RED);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_SWIZZLE_B,GL_RED);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_SWIZZLE_A,code==R8 ? GL_RED:GL_GREEN);
    }
    const bool packed = code==R8 || code==RG8 || code==RGB565;
    if (packed) glPixelStorei(GL_UNPACK_ALIGNMENT,1);
    for (unsigned l=0; l<img.levels; ++l) {
        const size_t bytes=levelBytes(code,w,h);
        if (code==ASTC4 || code==ETC2) {
            glCompressedTexImage2D(GL_TEXTURE_2D,l,
                code==ASTC4 ? GL_COMPRESSED_RGBA_ASTC_4x4:GL_COMPRESSED_RGB8_ETC2,
                w,h,0,GLsizei(bytes),px);
        } else {
            GLenum internal=GL_RGBA8, fmt=GL_RGBA, type=GL_UNSIGNED_BYTE;
            if (code==R8) { internal=GL_R8; fmt=GL_RED; }
            if (code==RG8) { internal=GL_RG8; fmt=GL_RG; }
            if (code==RGB565) { internal=GL_RGB565; fmt=GL_RGB; type=GL_UNSIGNED_SHORT_5_6_5; }
            glTexImage2D(GL_TEXTURE_2D,l,internal,w,h,0,fmt,type,px);
        }
        px+=bytes;
        w=std::max(1u,w/2);
        h=std::max(1u,h/2);
    }
    if (packed) glPixelStorei(GL_UNPACK_ALIGNMENT,4);
}
} // namespace ss_tex
