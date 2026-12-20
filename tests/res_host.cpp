#include "ss_res.h"
#include <cassert>
using namespace ss_res;

int main() {
    assert(eighths(nullptr) == 8 && eighths("") == 8 && eighths("x") == 8 && eighths("75x") == 8);
    assert(eighths("100") == 8 && eighths("150") == 8 && eighths("94") == 8);
    assert(eighths("88") == 7 && eighths("87") == 7 && eighths("75") == 6 && eighths("70") == 6);
    assert(eighths("63") == 5 && eighths("62") == 5 && eighths("50") == 4 && eighths("10") == 4 && eighths("-5") == 4);
    const int w[] = {0, 0, 0, 0, 320, 400, 480, 560, 640}, h[] = {0, 0, 0, 0, 264, 330, 396, 462, 528};
    for (int e = 4; e <= 8; ++e) {
        const char* v[] = {"", "", "", "", "50", "63", "75", "88", "100"};
        const Size s = size(640, 528, 1, v[e]);
        assert(s.w == w[e] && s.h == h[e] && s.eighths == e);
        // Los cuadros de 32 x 32 del juego quedan en píxeles enteros.
        assert((32 * s.w) % 640 == 0 && (32 * s.h) % 528 == 0);
    }
    // TUNA_SCALE > 1 gana: resolución aumentada sin reducción.
    const Size big = size(640, 528, 2, "50");
    assert(big.w == 1280 && big.h == 1056 && big.eighths == 8);
    const Size zero = size(640, 528, 0, "75");
    assert(zero.w == 480 && zero.h == 396);
    assert(!reduced());
    return 0;
}
