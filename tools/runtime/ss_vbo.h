#pragma once
#include <algorithm>
#include <atomic>
#include <cstdlib>
#include <cstdint>
#include <cstring>
#include <memory>
#include <vector>

namespace ss_vbo {
// Solo el hilo de presentación cambia de ventana. La preparación puede ir
// adelantada, así que cada cuadro lleva la ruta que realmente se usó.
struct Sample {
    unsigned route=0, hits=0;
    uint64_t bytes=0, saved=0, ns=0;
    bool packed=false;
};
struct Trial {
    std::atomic<unsigned> request{0}; // apagado, control, reutilización
    unsigned mode=0, step=0, frames=0, fast=0, packed=0;
    uint64_t bytes=0, saved=0, hits=0, ns=0, render=0, draws=0, indices=0;
    void reset() {
        frames=fast=packed=0;
        bytes=saved=hits=ns=render=draws=indices=0;
        request.store(!mode ? 0u : (mode==1 || step==1 || step==2 ? 2u : 1u));
    }
    void start(const char* v) {
        mode=step=0;
        if (v && !std::strcmp(v,"1")) mode=1;
        if (v && !std::strcmp(v,"2")) {
            mode=2;
            for (auto key:{"TUNA_SS_Z2","TUNA_SS_REGISTRO","TUNA_SS_POSTFX","TUNA_SS_PRESENTA",
                          "TUNA_SS_FETCH","TUNA_SS_FILA","TUNA_SS_POST"}) {
                const char* s=std::getenv(key);
                if (s && !std::strcmp(s,"2")) mode=0;
            }
        }
        reset();
    }
    void note(const Sample& s,uint64_t elapsed,uint64_t batches,uint64_t count) {
        if (!mode || !s.route) return;
        ++frames;
        fast+=s.route==2;
        packed+=s.packed;
        hits+=s.hits; bytes+=s.bytes; saved+=s.saved;
        ns+=s.ns; render+=elapsed; draws+=batches; indices+=count;
    }
    void next() {
        if (frames && mode==2) step=(step+1)%4;
        reset();
    }
};
inline Trial trial;
}
