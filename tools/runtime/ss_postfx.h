#pragma once
#include <cstdint>
#include <cstring>

// Prueba acotada al shader que sobrescribe por completo su textura de destino.
// Tanto el host como las copias se ejecutan en el hilo de render.
namespace ss_postfx {
template<class Item>
bool eligible(const Item& it, int width, int height) {
    const auto* cp = it.copy;
    const unsigned pf = it.copyPixFmt & 7;
    if (width != 640 || height != 528 || pf > 1 ||
        (cp[1] & 0xfffffu) != (336u | (224u << 10)) ||
        (cp[9] & ((1u << 14) | (1u << 15)))) return false;
    const unsigned fmt = cp[9] & 0x78;
    const bool half = (cp[9] & (1u << 9)) != 0;
    const int w = (cp[2] & 1023) + 1;
    const int h = ((cp[2] >> 10) & 1023) + 1;
    if (w == 152 && h == 85 && !half)
        return fmt == 0x60 || (fmt == 0x30 && pf == 1);
    return pf == 0 && fmt == 0x60 &&
           ((w == 42 && h == 76 && !half) || (w == 84 && h == 152 && half) ||
            (w == 85 && h == 152 && !half));
}

struct Counts {
    unsigned copies=0, saved=0, frames=0;
    uint64_t render=0, bind=0, hint=0, total=0, draws=0;
};
struct Test {
    unsigned mode=0, step=0;
    Counts counts{};
    void start(const char* value) {
        mode = value && !std::strcmp(value,"1") ? 1u :
               value && !std::strcmp(value,"2") ? 2u : 0u;
        step=0;
        counts={};
    }
    // A B B A reduce el sesgo de probar siempre el control primero.
    bool active() const { return mode==1 || (mode==2 && (step==1 || step==2)); }
    void next() {
        step=(step+1)%4;
        counts={};
    }
};
inline Test test;
}
