#pragma once
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <initializer_list>

namespace ss_pack24 {
// El hilo de presentación también ejecuta las conversiones. Evaluar una
// sola variante por ventana y evitar combinar dos pruebas alternadas.
inline unsigned requested() {
    const char* v=std::getenv("TUNA_SS_PACK24");
    if (!v || (std::strcmp(v,"1") && std::strcmp(v,"2"))) return 0;
    const char* region=std::getenv("TUNA_SS_REGION");
    if (region && (!std::strcmp(region,"1") || !std::strcmp(region,"2"))) return 0;
    if (*v=='2') {
        for (auto key:{"TUNA_SS_VBO","TUNA_SS_Z2","TUNA_SS_REGISTRO","TUNA_SS_POSTFX",
                       "TUNA_SS_PRESENTA","TUNA_SS_FETCH","TUNA_SS_FILA","TUNA_SS_POST"}) {
            const char* other=std::getenv(key);
            if (other && !std::strcmp(other,"2")) return 0;
        }
    }
    return unsigned(*v-'0');
}
struct Counts {
    unsigned frames=0, to6=0, from6=0, packed=0;
    uint64_t render=0, batches=0, indices=0;
};
struct Trial {
    unsigned mode=0, step=0;
    Counts counts{};
    bool active() const { return mode==1 || (mode==2 && (step==1 || step==2)); }
    void next() {
        if (mode==2 && (counts.to6 || counts.from6)) step=(step+1)%4;
        counts={};
    }
};
inline Trial trial;
}
