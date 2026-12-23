#pragma once
#include <GLES3/gl32.h>
#include <atomic>
#include <cstdint>
#include <vector>
#include "port/port.h"

namespace ss_datos {
// La elección queda congelada al iniciar la construcción de cada cuadro.
inline std::atomic<bool> compact{false};

struct Buffers {
    bool split=false, narrow=false;
    std::vector<float> pixel;
    std::vector<uint16_t> ids;

    void reset(bool enabled) {
        split=narrow=enabled;
        ids.clear();
        pixel.clear();
    }
    void expand(std::vector<uint32_t>& wide) {
        if (!narrow) return;
        wide.assign(ids.begin(),ids.end());
        ids.clear();
        narrow=false;
    }
    void append(std::vector<uint32_t>& wide,uint32_t n,uint32_t id) {
        if (narrow && id>UINT16_MAX) expand(wide);
        if (narrow) ids.insert(ids.end(),n,uint16_t(id));
        else wide.insert(wide.end(),n,id);
    }
    void finish(std::vector<uint32_t>& wide) {
        if (split && pixel.empty()) pixel.resize(4,0.f);
        if (ids.empty() && wide.empty()) append(wide,1,0);
    }
};

struct Sample {
    bool split=false, narrow=false, changed=false, failed=false, measured=false;
    uint64_t vertices=0, vertex=0, pixel=0, savedStates=0, other=0;
    int64_t stateNs=0, idNs=0, cpuNs=0;
};

// El mismo usampler2D devuelve uint con ambos formatos. No reasignar una
// textura inmutable de un formato al otro sin renovar antes su almacenamiento.
template<class FrameBuffers,class Put>
inline void sendIds(FrameBuffers& fb,Buffers& b,std::vector<uint32_t>& wide,Put put,Sample& s) {
    const bool renew=fb.ssU16!=b.narrow;
    if (renew) fb.dtexH[3]=0;
    s.changed=renew;
    if (b.narrow) {
        const bool created=!fb.dtex[3] || !fb.dtexH[3] || b.ids.size()>size_t(fb.dtexH[3])*4096;
        put(3,GL_R16UI,GL_RED_INTEGER,GL_UNSIGNED_SHORT,b.ids.data(),b.ids.size(),2);
        fb.ssU16=true;
        // Comprobar solo las reservas, nunca leer los píxeles durante el juego.
        if (created) {
            GLint internal=0;
            glGetTexLevelParameteriv(GL_TEXTURE_2D,0,GL_TEXTURE_INTERNAL_FORMAT,&internal);
            if (internal!=GL_R16UI) {
                s.failed=true;
                b.expand(wide);
                fb.dtexH[3]=0;
            }
        }
    }
    if (!b.narrow) {
        put(3,GL_R32UI,GL_RED_INTEGER,GL_UNSIGNED_INT,wide.data(),wide.size(),4);
        fb.ssU16=false;
    }
    s.narrow=b.narrow;
    s.vertices=b.narrow ? b.ids.size() : wide.size();
}

struct Window {
    unsigned n=0, split=0, narrow=0, changes=0, errors=0;
    uint64_t vertices=0, compactIds=0, vertex=0, pixel=0, savedStates=0, other=0;
    int64_t states=0, ids=0, cpu=0;
    void take(const Sample& s) {
        ++n;
        split+=s.split;
        narrow+=s.narrow;
        changes+=s.changed;
        errors+=!s.measured || s.failed || (s.narrow && !s.split) ||
            !s.vertices || !s.vertex || !s.pixel || s.stateNs<0 || s.idNs<0 || s.cpuNs<0;
        vertices+=s.vertices;
        if (s.narrow) compactIds+=s.vertices;
        vertex+=s.vertex;
        pixel+=s.pixel;
        savedStates+=s.savedStates;
        other+=s.other;
        states+=s.stateNs;
        ids+=s.idNs;
        cpu+=s.cpuNs;
    }
    void report(unsigned step,unsigned route) {
        const double ms=(n ? n : 1u)*1e6;
        using U=unsigned long long;
        port_log("[ss-datos] paso=%u ruta=%u cuadros=%u separados=%u cortos=%u cambios=%u errores=%u "
                 "vertices=%llu ids16=%llu vs_B=%llu fs_B=%llu estados_ahorro_B=%llu otros_B=%llu "
                 "estados_ms=%.3f ids_ms=%.3f cpu_preparar_ms=%.3f",
                 step,route,n,split,narrow,changes,errors,U(vertices),U(compactIds),U(vertex),U(pixel),
                 U(savedStates),U(other),states/ms,ids/ms,cpu/ms);
        *this={};
    }
};
inline Window window;
}
