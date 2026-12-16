#pragma once
// Solo hilo de render. Las dos optimizaciones se pueden medir por separado.
#include <GLES3/gl32.h>
#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include "port/port.h"
#include "ss_render.h"

namespace ss_efb {
inline unsigned mode() {
    static const unsigned value = [] {
        const char* e = std::getenv("TUNA_SS_EFB");
        return e && *e >= '0' && *e <= '3' && !e[1] ? unsigned(*e - '0') : 3u;
    }();
    return value;
}

struct Stats {
    unsigned swaps = 0, reused = 0, created = 0, count = 0;
    static constexpr unsigned window = 120;
    int64_t elapsed[window]{};

    void finish(int64_t ns, unsigned bytes) {
        elapsed[count++] = ns;
        if (count < window) return;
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
