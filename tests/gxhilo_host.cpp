// ss_gxhilo.h con un procesador de prueba: comandos de largo variable que a
// veces quedan a medias, publicaciones al azar, saltos del anillo, sync y
// cuadros. Lo procesado debe ser exactamente lo escrito, en orden.
#include "ss_gxhilo.h"
#include <cassert>
#include <cstdio>
#include <random>

namespace {
uint8_t* gWp;
uint8_t* gLimit;
ss_gxhilo::Pipe* gPipe;
std::vector<uint32_t> gSeen;      // id de cada comando procesado (hilo GX)
std::vector<int> gOps;
std::thread::id gWorker;

// Comando: 0xA5, largo n (1 byte), id (4 bytes), n bytes de relleno = id & 0xFF.
size_t process(const uint8_t* d, size_t len) {
    assert(std::this_thread::get_id() == gWorker);
    size_t pos = 0;
    while (pos < len) {
        if (d[pos] == 0) { pos++; continue; }       // NOP
        assert(d[pos] == 0xA5);
        if (pos + 6 > len) return pos;
        const size_t n = d[pos + 1];
        if (pos + 6 + n > len) return pos;
        uint32_t id;
        std::memcpy(&id, d + pos + 2, 4);
        for (size_t i = 0; i < n; i++) assert(d[pos + 6 + i] == uint8_t(id));
        gSeen.push_back(id);
        pos += 6 + n;
    }
    return pos;
}

void init() { gWorker = std::this_thread::get_id(); }

void put(uint8_t v) {
    *gWp++ = v;
    if (gWp >= gLimit) gPipe->overflow(gWp, gLimit);
}

void opA() { gOps.push_back(int(gSeen.size())); }
}  // namespace

int main() {
    assert(!ss_gxhilo::requested());
    const size_t kRing = 3u << 20;   // pocas vueltas de 1 MiB: muchos saltos
    std::vector<uint8_t> ring(kRing);
    ss_gxhilo::Pipe pipe;
    gPipe = &pipe;
    pipe.start(ring.data(), kRing, process, init, gWp, gLimit);
    assert(pipe.running());
    std::mt19937 rng(1234);
    const uint32_t kCmds = 400000;
    std::vector<size_t> opAt;
    for (uint32_t id = 1; id <= kCmds; id++) {
        const uint8_t n = uint8_t(rng() % 200);
        put(0xA5);
        put(n);
        for (int b = 0; b < 4; b++) put(uint8_t(id >> (8 * b)));
        for (uint8_t i = 0; i < n; i++) {
            put(uint8_t(id));
            if (rng() % 5000 == 0) pipe.publish(gWp, gLimit);   // GXFlush a media orden
        }
        if (rng() % 3 == 0) put(0);
        const unsigned r = rng() % 1000;
        if (r < 40) pipe.publish(gWp, gLimit);
        else if (r < 42) {
            pipe.sync(gWp, gLimit, int(r % 3));
            assert(gSeen.size() == id);        // sync: todo procesado
        } else if (r < 45) pipe.frame(gWp, gLimit);
        else if (r == 45) {
            opAt.push_back(id);
            pipe.op(gWp, gLimit, opA);
        }
    }
    pipe.sync(gWp, gLimit);
    pipe.stop();
    assert(gSeen.size() == kCmds);
    for (uint32_t i = 0; i < kCmds; i++) assert(gSeen[i] == i + 1);
    assert(gOps.size() == opAt.size());
    for (size_t i = 0; i < opAt.size(); i++) assert(size_t(gOps[i]) == opAt[i]);
    const auto st = pipe.takeStats();
    assert(st.wraps > 10 && st.carries > 0 && st.syncs > 0 && st.frames > 0);
    assert(st.syncByReason[0] + st.syncByReason[1] + st.syncByReason[2] + st.syncByReason[3] == st.syncs);
    // Sin GXFlush, se publica igual cada 16 KiB: un paquete por cada 16 KiB como mínimo.
    {
        ss_gxhilo::Pipe p2;
        gPipe = &p2;
        gSeen.clear();
        std::vector<uint8_t> r2(kRing);
        p2.start(r2.data(), kRing, process, init, gWp, gLimit);
        for (uint32_t id = 1; id <= 20000; id++) {
            put(0xA5); put(10);
            for (int b = 0; b < 4; b++) put(uint8_t(id >> (8 * b)));
            for (int i = 0; i < 10; i++) put(uint8_t(id));
        }
        const auto s2 = p2.takeStats();
        assert(s2.packets >= 20000 * 16 / ss_gxhilo::Pipe::kStream);
        p2.sync(gWp, gLimit);
        assert(gSeen.size() == 20000);
        p2.stop();
    }
    std::printf("gxhilo: %u comandos, %llu paquetes, %llu vueltas, %llu a medias, espera %.1f ms\n", kCmds,
                (unsigned long long)st.packets, (unsigned long long)st.wraps, (unsigned long long)st.carries,
                st.waitNs / 1e6);
    return 0;
}
