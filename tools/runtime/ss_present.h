#pragma once
#include <chrono>
#include <condition_variable>
#include <cstring>
#include <mutex>

namespace gpu {
void ssWaitPrepared();
}

namespace ss_present {
// El contador de ejecuciones se reinicia cada diez segundos. El contenido
// dibujado solo cambia al recibir otro cuadro o perder el cuadro actual.
struct DrawState {
    bool valid=false;
    bool take(bool black, bool fresh, bool hasFrame, bool makesCopies) {
        if (!hasFrame) valid=false;
        if (black) {
            if (fresh) valid=makesCopies;
            return fresh && makesCopies;
        }
        if (!fresh && (valid || !hasFrame)) return false;
        valid=true;
        return true;
    }
};

inline unsigned mode(const char* value) {
    if (value && !std::strcmp(value, "1")) return 1;
    if (value && !std::strcmp(value, "2")) return 2;
    return 0;
}

// Cola de notificación independiente de workCv (productor) y takenCv (consumo).
// No extrae el cuadro. El único consumidor sigue siendo Renderer::update().
struct Ready {
    std::condition_variable cv;
    template<class T> void wait(std::mutex& mutex, const T& slot) {
        std::unique_lock<std::mutex> lock(mutex);
        cv.wait_for(lock, std::chrono::milliseconds(8), [&] { return bool(slot); });
    }
};

struct Window {
    unsigned fresh = 0, repeated = 0, black = 0, waits = 0, samples = 0;
    double waitSeconds = 0, previous = 0;
    unsigned hist[1002]{}; // 1001 agrupa los intervalos superiores a 1 s.

    void swap(double now, bool isBlack, bool newFrame) {
        if (isBlack) { ++black; previous = 0; return; }
        if (!newFrame) { ++repeated; return; }
        ++fresh;
        if (previous > 0 && now >= previous) {
            const double ms = (now - previous) * 1000;
            ++hist[ms > 1000 ? 1001 : unsigned(ms + 0.5)];
            ++samples;
        }
        previous = now;
    }

    unsigned p95() const {
        if (!samples) return 0;
        unsigned rank = samples - samples / 20;
        for (unsigned i = 0; i <= 1001; ++i) {
            if (hist[i] >= rank) return i;
            rank -= hist[i];
        }
        return 0;
    }
};

struct Policy {
    const unsigned setting;
    bool active;
    double lastSwap = 0;
    Window window{};

    explicit Policy(const char* value) : setting(mode(value)), active(setting == 1) {}

    bool canWait(double now, bool vsync, bool black, bool wasBlack, bool visible,
                 bool shot, bool windowEvent, bool debug) const {
        return active && vsync && !black && !wasBlack && visible && !shot &&
               !windowEvent && !debug && lastSwap > 0 && now - lastSwap < 0.032;
    }

    void swap(double now, bool black, bool fresh) {
        lastSwap = now;
        window.swap(now, black, fresh);
    }
    void next() {
        window = {};
        if (setting == 2) active = !active;
    }
};
}
