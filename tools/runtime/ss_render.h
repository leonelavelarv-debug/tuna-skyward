#pragma once
#include <GLES3/gl32.h>
#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <cstdint>
#include <vector>
#include "port/port.h"

namespace ss_render {
// Bits independientes para comparar con el mismo ejecutable e idioma.
inline unsigned flags() {
    static const unsigned value=[] {
        const char* e=std::getenv("TUNA_SS_RENDER");
        return e && e[0]>='0' && e[0]<='7' && !e[1] ? unsigned(e[0]-'0') : 7u;
    }();
    return value;
}

// Etiqueta de la reserva. Se almacena como RGBA8, pero en RGB8_Z24
// las lecturas del juego deben devolver alfa 1 incluso después de un blit.
constexpr GLenum opaque=0xFFFFFFFFu;
inline GLenum format(int mode) {
    switch (mode) {
        case 2: case 4: case 6: case 7: case 8: return GL_R8;
        case 3: case 5: case 9: case 10: return GL_RG8;
        default: return GL_RGBA8;
    }
}
inline unsigned bpp(GLenum fmt) { return fmt==GL_R8 ? 1 : fmt==GL_RG8 ? 2 : 4; }
inline void storage(GLenum fmt,int w,int h) {
    if (fmt==opaque) {
        glTexStorage2D(GL_TEXTURE_2D,1,GL_RGBA8,w,h);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_SWIZZLE_A,GL_ONE);
        return;
    }
    glTexStorage2D(GL_TEXTURE_2D,1,fmt,w,h);
    if (fmt!=GL_RGBA8) {
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_SWIZZLE_G,GL_RED);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_SWIZZLE_B,GL_RED);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_SWIZZLE_A,fmt==GL_R8 ? GL_RED : GL_GREEN);
    }
}

// Cada índice es local al lote. Reservar 0xffff para primitive restart.
// Se conserva la lista original para las capturas y para un segundo replay.
inline bool pack(const std::vector<uint32_t>& src,std::vector<uint16_t>& dst) {
    if (src.empty() || *std::max_element(src.begin(),src.end())>=65535u) return false;
    dst.assign(src.begin(),src.end());
    return true;
}

struct Rect { int x,y,w,h; };
inline Rect clipped(const int sc[4],int w,int h,float fx,float fy) {
    auto clip=[](int v,float scale,int limit) {
        return std::clamp(int(std::lround(v*scale)),0,limit);
    };
    int x=clip(sc[0],fx,w), right=clip(sc[2],fx,w);
    int top=clip(sc[1],fy,h), bottom=clip(sc[3],fy,h);
    return {x,h-bottom,std::max(0,right-x),std::max(0,bottom-top)};
}

// Tiempos de pared del hilo que llama a GL. El controlador puede esperar
// trabajo anterior en cualquier llamada. No se fuerza sincronización GPU.
enum Phase { Color, Depth, Display, Repack, Logic, Count };
struct Profile {
    int64_t ns[Count]{};
    unsigned calls[Count]{};
    uint64_t saved=0, ibo=0, draws=0, programs=0;
    unsigned frames=0, compactFrames=0, joins=0;
    int64_t elapsed=0;
    void add(Phase phase,int64_t start) {
        ns[phase]+=port_host_time_ns()-start;
        ++calls[phase];
    }
    void finish(int64_t total,size_t indices,bool small) {
        elapsed+=total;
        if (small) { ++compactFrames; ibo+=indices*2; }
        if (++frames<120) return;
        int64_t other=elapsed;
        for (auto n:ns) other-=n;
        const double unit=1.0/(frames*1e6);
        port_log("[ss-render] modo=%u n=%u ms_cuadro color=%.2f z=%.2f xfb=%.2f formato=%.2f or=%.2f resto=%.2f "
                 "copias=%u/%u/%u cambios=%u or_n=%u lotes=%llu programas=%llu enlaces_evitados=%u "
                 "destino_KiB_ahorrados=%llu i16=%u indices_KiB_ahorrados=%llu",
                 flags(),frames,ns[Color]*unit,ns[Depth]*unit,ns[Display]*unit,ns[Repack]*unit,
                 ns[Logic]*unit,other*unit,calls[Color],calls[Depth],calls[Display],calls[Repack],
                 calls[Logic],(unsigned long long)draws,(unsigned long long)programs,joins,
                 (unsigned long long)(saved/1024),compactFrames,(unsigned long long)(ibo/1024));
        *this={};
    }
};
inline Profile profile;
} // namespace ss_render
