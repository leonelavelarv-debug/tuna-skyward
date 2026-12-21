#pragma once
// tuna-skyward: perfil para PGO del código traducido.
//
// Con PGO=generar, scripts/compilar_aarch64.sh instrumenta el código traducido
// (-fprofile-generate): el binario cuenta cuántas veces pasa por cada rama.
// Aquí el host le da nombre al archivo (skyward-pgo.profraw en la carpeta del
// port, o TUNA_SS_PGO_ARCHIVO) y lo guarda cada 2 minutos en otro hilo, para
// no perderlo si el juego se cierra a la fuerza. Cada guardado reemplaza el
// anterior con los contadores acumulados. En un binario normal estas
// funciones no existen (símbolos débiles) y nada de esto corre.
#include <atomic>
#include <cstdint>
#include <cstdlib>
#include <thread>

#include "port/port.h"

extern "C" int __llvm_profile_write_file(void) __attribute__((weak));
extern "C" void __llvm_profile_set_filename(const char*) __attribute__((weak));

namespace ss_pgo {

inline bool instrumented() { return __llvm_profile_write_file != nullptr && __llvm_profile_set_filename != nullptr; }

inline const char* path() {
    const char* f = std::getenv("TUNA_SS_PGO_ARCHIVO");
    return f && *f ? f : "skyward-pgo.profraw";
}

inline void start() {
    if (!instrumented()) return;
    __llvm_profile_set_filename(path());
    port_log("[ss-pgo] binario instrumentado: el perfil se guarda cada 2 min en %s", path());
}

// Hilo principal, en cada vuelta: guarda el perfil cada 120 s sin bloquear.
inline void tick() {
    if (!instrumented()) return;
    static int64_t last = 0;
    static std::atomic<bool> busy{false};
    const int64_t now = port_host_time_ns();
    if (!last) last = now;
    if (now - last < 120LL * 1000000000LL || busy.load()) return;
    last = now;
    busy.store(true);
    std::thread([] {
        const int r = __llvm_profile_write_file();
        port_log("[ss-pgo] perfil guardado en %s (%s)", path(), r == 0 ? "bien" : "error");
        busy.store(false);
    }).detach();
}

}  // namespace ss_pgo
