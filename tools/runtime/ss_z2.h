#pragma once
#include <cstdint>
#include <cstdlib>
#include <cstring>

// Ventanas del hilo de presentación. Las copias Z no se agrupan ni se omiten.
namespace ss_z2 {
struct Counts {
    unsigned frames=0, matched=0, hits=0, groups=0;
    uint64_t renderNs=0, draws=0;
};

struct Trial {
    unsigned mode=0, step=0;
    Counts counts{};
    void start(const char* value) {
        *this={};
        if (value && !std::strcmp(value,"1")) mode=1;
        if (value && !std::strcmp(value,"2")) {
            const char* others[]={"TUNA_SS_REGISTRO","TUNA_SS_PRESENTA","TUNA_SS_POSTFX",
                                  "TUNA_SS_FETCH","TUNA_SS_POST","TUNA_SS_FILA"};
            for (auto k:others) {
                const char* v=std::getenv(k);
                if (v && !std::strcmp(v,"2")) return;
            }
            mode=2;
        }
    }
    bool active() const { return mode==1 || (mode==2 && (step==1 || step==2)); }
    void next() {
        if (mode==2 && counts.matched) step=(step+1)%4;
        counts={};
    }
};
inline Trial trial;
}
