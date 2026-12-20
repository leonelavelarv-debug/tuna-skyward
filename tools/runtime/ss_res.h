#pragma once
// tuna-skyward: resolución interna del EFB (TUNA_SS_RES, en porcentaje).
//
// El EFB de la Wii mide 640 x 528. La RG35XX H muestra 640 x 480, así que a
// escala 1 cada copia del EFB y cada cambio de formato mueve unos 338 000
// píxeles de color y profundidad. En la Mali-G31 (GPU por bloques) cada copia
// cierra la pasada de render: el color y la Z se escriben a memoria y se
// vuelven a leer. Reducir el EFB reduce ese tráfico en proporción al área.
//
// Se redondea a octavos de 4/8 a 8/8 para que los cuadros de 32 x 32 del
// juego (fila 456) y el EFB completo caigan en píxeles enteros:
//   8/8 640x528   7/8 560x462   6/8 480x396   5/8 400x330   4/8 320x264
// TUNA_SCALE > 1 tiene prioridad (resolución aumentada, sin reducción).
#include <cstdlib>

namespace ss_res {

struct Size {
    int w, h, eighths;
};

// "75" -> 6. Vacío, inválido o >= 100 -> 8 (sin cambio). Menos de 50 -> 4.
inline int eighths(const char* value) {
    if (!value || !*value) return 8;
    char* end = nullptr;
    const long percent = std::strtol(value, &end, 10);
    if (end == value || *end) return 8;
    if (percent >= 100) return 8;
    const long e = (percent * 8 + 50) / 100;
    return e < 4 ? 4 : e > 8 ? 8 : int(e);
}

inline Size size(int baseW, int baseH, int scale, const char* value) {
    if (scale < 1) scale = 1;
    const int e = scale > 1 ? 8 : eighths(value);
    return {baseW * scale * e / 8, baseH * scale * e / 8, e};
}

// La presentación usa filtro lineal solo cuando el EFB es menor que el nativo.
inline bool& reduced() {
    static bool value = false;
    return value;
}

}  // namespace ss_res
