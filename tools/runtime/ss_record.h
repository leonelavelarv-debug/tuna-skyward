#pragma once
#include <cstdint>
#include <cstdlib>
#include <cstring>

namespace ss_record {
// El bit alto no puede ser un ordinal real en H700. Solo vtxRec ocuparía 8 GiB.
// Se conserva la tabla completa para los lotes mixtos y para el control.
constexpr uint32_t direct = 0x80000000u;
constexpr uint32_t mixed = ~0u;
inline unsigned mode() {
    static const unsigned selected = [] {
        const char* env = std::getenv("TUNA_SS_REGISTRO");
        if (env && !std::strcmp(env, "1")) return 1u;
        if (!env || std::strcmp(env, "2")) return 0u;
        const char* tests[] = {"TUNA_SS_POSTFX", "TUNA_SS_PRESENTA", "TUNA_SS_FETCH",
                               "TUNA_SS_POST", "TUNA_SS_FILA"};
        for (auto key : tests) {
            const char* value = std::getenv(key);
            if (value && !std::strcmp(value,"2")) return 0u;
        }
        return 2u;
    }();
    return selected;
}

struct Window {
    unsigned step=0, frames=0, draws=0, eligible=0, sent=0;
    uint64_t indices=0, eligibleIndices=0, renderNs=0;
    bool active() const {
        return mode()==1 || (mode()==2 && (step==1 || step==2));
    }
    uint32_t uniform(uint32_t ordinal,uint32_t record,uint32_t count,bool use) {
        ++draws;
        indices+=count;
        if (record<direct) {
            ++eligible;
            eligibleIndices+=count;
            if (use) {
                ++sent;
                return direct | record;
            }
        }
        return ordinal;
    }
    void next() {
        const unsigned nextStep=(step+1)%4;
        *this={};
        step=nextStep;
    }
};
// Solo el hilo principal toca los contadores. El compilador consulta mode().
inline Window window;
}
