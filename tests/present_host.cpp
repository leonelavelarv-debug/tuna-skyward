#include "ss_present.h"
#include <cassert>
#include <initializer_list>
#include <thread>
using namespace ss_present;

int main() {
    assert(!mode(nullptr) && !mode("1x") && !mode("3"));
    Policy off(nullptr), on("1"), test("2");
    DrawState drawn;
    assert(!drawn.take(false,false,false,false));
    assert(drawn.take(false,false,true,false));
    for (int i=0;i<5;++i) {
        on.next();
        assert(!drawn.take(false,false,true,false));
    }
    assert(drawn.take(false,true,true,false));
    assert(!drawn.take(true,false,true,false));
    assert(!drawn.take(false,false,true,false));
    assert(!drawn.take(true,true,true,false));
    assert(drawn.take(false,false,true,false));
    assert(drawn.take(true,true,true,true));
    assert(!drawn.take(false,false,true,false));
    assert(!drawn.take(false,false,false,false));
    assert(drawn.take(false,false,true,false));
    auto allowed = [](const Policy& p, double t) {
        return p.canWait(t, true, false, false, true, false, false, false);
    };
    assert(!allowed(on, 1));
    for (auto* p : {&off, &on, &test}) p->swap(1, false, true);
    assert(!allowed(off, 1.001) && allowed(on, 1.001) && !allowed(test, 1.001));
    test.next();
    assert(allowed(test, 1.031) && !allowed(test, 1.033));
    for (int i=0; i<7; ++i) {
        bool v[] = {true, false, false, true, false, false, false};
        v[i] = !v[i];
        assert(!test.canWait(1.001, v[0], v[1], v[2], v[3], v[4], v[5], v[6]));
    }
    // El primer cuadro de un bloque y el primero después de negro no forman intervalo.
    test.swap(1.10, false, true);
    test.swap(1.11, false, false);
    test.swap(1.20, false, true);
    test.swap(1.25, true, true);
    test.swap(2.00, false, true);
    const auto& w = test.window;
    assert(w.fresh == 3 && w.repeated == 1 && w.black == 1);
    assert(w.samples == 1 && w.p95() == 100);
    test.next();
    assert(!test.active && !w.fresh && !w.p95());
    on.next();
    assert(on.active);
    Window hist;
    for (int i = 0; i < 20; ++i) hist.swap(1.0 + i * .01, false, true);
    hist.swap(5, false, true);
    assert(hist.samples == 20 && hist.p95() == 10 && hist.hist[1001] == 1);

    Ready ready;
    std::mutex lock;
    bool slot = false;
    auto start = std::chrono::steady_clock::now();
    ready.wait(lock, slot);
    assert(std::chrono::steady_clock::now() - start >= std::chrono::milliseconds(7));
    std::thread producer([&] {
        std::lock_guard<std::mutex> guard(lock);
        slot = true;
        ready.cv.notify_one();
    });
    ready.wait(lock, slot);
    producer.join();
    ready.wait(lock, slot); // señal anterior a la espera
    assert(slot);
}
