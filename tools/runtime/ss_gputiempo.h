#pragma once
// tuna-skyward: tiempo de GPU por etapa del cuadro (TUNA_SS_GPUTIEMPO=1).
//
// [ss-render] mide el tiempo de pared del hilo principal en cada llamada GL:
// el controlador puede esperar a la GPU en cualquiera, así que no dice cuánto
// trabajó la GPU. Aquí cada etapa (dibujos, copias de color, copias Z, XFB,
// cambios de formato) va dentro de una consulta GL_TIME_ELAPSED_EXT
// (GL_EXT_disjoint_timer_query). Los resultados se leen cuadros después, sin
// bloquear, y cada 120 cuadros sale [ss-gputiempo].
//
// En la Mali (por bloques) los fragmentos de una pasada se procesan cuando la
// pasada se cierra, normalmente en la copia siguiente: el tiempo de "color"
// incluye el sombreado de los dibujos anteriores a la copia, y "dibujos" es
// sobre todo vértices y reparto en bloques. Lo útil es el total contra los
// ~90 ms del hilo principal: si la GPU suma casi lo mismo, manda la GPU; si
// suma mucho menos, manda el controlador o la sincronización.
#include <GLES3/gl32.h>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <vector>

#include "port/port.h"

namespace ss_gputiempo {

enum Cat { Dibujos, Color, Z, Xfb, Formato, NCat };
constexpr GLenum kTimeElapsed = 0x88BF;  // GL_TIME_ELAPSED_EXT
constexpr GLenum kDisjoint = 0x8FBB;     // GL_GPU_DISJOINT_EXT

struct State {
    int mode = -1;  // -1 sin decidir, 0 apagado, 1 midiendo
    std::vector<GLuint> pool;
    struct Pending {
        GLuint query;
        int cat;
        uint64_t frame;
    };
    std::vector<Pending> pending;
    GLuint active = 0;
    int activeCat = -1;
    uint64_t frame = 0, lastFrame = 0;
    double ns[NCat]{};
    unsigned counts[NCat]{};
    unsigned frames = 0, lost = 0;
};

inline State& state() {
    static State s;
    return s;
}

inline bool supported() {
    GLint n = 0;
    glGetIntegerv(GL_NUM_EXTENSIONS, &n);
    for (GLint i = 0; i < n; ++i) {
        const char* e = reinterpret_cast<const char*>(glGetStringi(GL_EXTENSIONS, GLuint(i)));
        if (e && !std::strcmp(e, "GL_EXT_disjoint_timer_query")) return true;
    }
    return false;
}

inline bool on() {
    State& s = state();
    if (s.mode < 0) {
        const char* e = std::getenv("TUNA_SS_GPUTIEMPO");
        s.mode = e && !std::strcmp(e, "1") ? 1 : 0;
        if (s.mode && !supported()) {
            port_log("[ss-gputiempo] el controlador no tiene GL_EXT_disjoint_timer_query: sin medición");
            s.mode = 0;
        } else if (s.mode) {
            port_log("[ss-gputiempo] midiendo el tiempo de GPU por etapa");
        }
    }
    return s.mode == 1;
}

inline void stop() {
    State& s = state();
    if (!s.active) return;
    glEndQuery(kTimeElapsed);
    s.pending.push_back({s.active, s.activeCat, s.frame});
    s.active = 0;
    s.activeCat = -1;
}

// La etapa que empieza ahora; no hace nada si es la misma que la activa.
inline void phase(int cat) {
    if (!on()) return;
    State& s = state();
    if (s.active && s.activeCat == cat) return;
    stop();
    GLuint q = 0;
    if (!s.pool.empty()) {
        q = s.pool.back();
        s.pool.pop_back();
    } else {
        glGenQueries(1, &q);
    }
    glBeginQuery(kTimeElapsed, q);
    s.active = q;
    s.activeCat = cat;
}

inline void report() {
    State& s = state();
    if (s.frames < 120) return;
    double total = 0;
    for (double v : s.ns) total += v;
    const double unit = 1.0 / (s.frames * 1e6);
    port_log("[ss-gputiempo] n=%u ms_gpu_cuadro total=%.2f dibujos=%.2f color=%.2f z=%.2f xfb=%.2f formato=%.2f "
             "etapas_color=%.1f perdidas=%u",
             s.frames, total * unit, s.ns[Dibujos] * unit, s.ns[Color] * unit, s.ns[Z] * unit, s.ns[Xfb] * unit,
             s.ns[Formato] * unit, double(s.counts[Color]) / s.frames, s.lost);
    for (double& v : s.ns) v = 0;
    for (unsigned& c : s.counts) c = 0;
    s.frames = 0;
    s.lost = 0;
}

// Lee, sin esperar, las consultas que ya terminaron (en orden).
inline void resolve() {
    State& s = state();
    GLint disjoint = 0;
    glGetIntegerv(kDisjoint, &disjoint);
    size_t i = 0;
    for (; i < s.pending.size(); ++i) {
        const State::Pending& p = s.pending[i];
        GLuint available = 0;
        glGetQueryObjectuiv(p.query, GL_QUERY_RESULT_AVAILABLE, &available);
        if (!available) break;
        GLuint ns = 0;
        glGetQueryObjectuiv(p.query, GL_QUERY_RESULT, &ns);
        if (p.frame != s.lastFrame) {
            s.lastFrame = p.frame;
            ++s.frames;
            report();
        }
        if (disjoint) ++s.lost;
        else {
            s.ns[p.cat] += ns;
            ++s.counts[p.cat];
        }
        s.pool.push_back(p.query);
    }
    s.pending.erase(s.pending.begin(), s.pending.begin() + long(i));
}

inline void beginFrame() {
    if (!on()) return;
    resolve();
    ++state().frame;
    phase(Dibujos);
}

inline void endFrame() {
    if (!on()) return;
    stop();
}

}  // namespace ss_gputiempo
