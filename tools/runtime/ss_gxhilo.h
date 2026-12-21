#pragma once
// tuna-skyward: GX en su propio hilo (TUNA_SS_GXHILO=1).
//
// Sin esto, el hilo del juego escribe los comandos GX en un búfer y, en cada
// GXFlush, draw done o fin de cuadro, los interpreta y graba él mismo con
// gpu::process: unos 25 ms de cada cuadro de ~100 ms (perfil del 20 de
// diciembre, hilo del juego al 99 %). Con el hilo GX, el juego solo publica
// los bytes y sigue; otro núcleo los procesa en el mismo orden.
//
// Es lo que hace la Wii: la GPU lee la FIFO a su ritmo y el juego se
// sincroniza con draw done, tokens y el fin de cuadro. Aquí el juego espera al
// hilo GX en esos mismos puntos (sync) y nunca va más de un cuadro adelante
// (frame). Lo que el juego escriba en memoria después de mandar un comando y
// antes de que el hilo GX lo procese puede verse en ese cuadro: por eso es una
// opción, apagada por defecto, hasta medirla en la consola.
//
// Anillo de un productor (hilo del juego) y un consumidor (hilo GX). Las
// posiciones lógicas crecen sin volver a cero; la física es la del anillo.
// Un comando que quedó a medias al final de un paquete (GXFlush en medio de
// un comando, o el salto al principio del anillo) se guarda y se antepone al
// siguiente paquete, igual que el búfer de un solo hilo lo movía al principio.
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <mutex>
#include <thread>
#include <vector>

namespace ss_gxhilo {

inline bool requested() {
    static const bool on = [] {
        const char* v = std::getenv("TUNA_SS_GXHILO");
        return v && *v && std::strcmp(v, "0") != 0;
    }();
    return on;
}

class Pipe {
public:
    using Process = size_t (*)(const uint8_t* data, size_t len);  // bytes consumidos
    using Op = void (*)();
    using ThreadInit = void (*)();

    static constexpr size_t kSlack = 64;        // lo que una escritura puede pasar del límite
    static constexpr size_t kMinRoom = 1u << 20; // espacio libre mínimo antes de seguir escribiendo
    // Publicar cada 16 KiB aunque el juego no llame a GXFlush: así el hilo GX
    // trabaja mientras el juego sigue escribiendo (como la GPU de la Wii, que
    // lee la FIFO sin esperar). Sin esto, Skyward Sword solo publicaba en sus
    // 3 esperas por cuadro y el hilo GX nunca corría a la vez que el juego.
    static constexpr size_t kStream = 16u << 10;

    struct Stats {
        uint64_t packets = 0, carries = 0, wraps = 0;
        uint64_t waitNs = 0, syncs = 0, frames = 0;
        uint64_t syncByReason[4] = {0, 0, 0, 0};    // 0 otro, 1 token del PE, 2 draw done
        uint64_t syncWaitNs[4] = {0, 0, 0, 0};
    };

    // ring: memoria del anillo (size bytes, mayor que 2 * kMinRoom).
    void start(uint8_t* ring, size_t size, Process process, ThreadInit init, uint8_t*& wp, uint8_t*& limit) {
        ring_ = ring;
        size_ = size;
        process_ = process;
        init_ = init;
        chunk_ = 0;
        lap_ = 0;
        wp = ring_;
        limit = ring_ + streamLimit(0, size_ - kSlack);
        worker_ = std::thread([this] { run(); });
        running_ = true;
    }

    bool running() const { return running_; }

    // Hilo del juego: los bytes escritos desde la última publicación pasan al hilo GX.
    void publish(uint8_t*& wp, uint8_t*& limit) {
        const size_t w = size_t(wp - ring_);
        if (w > chunk_) {
            push(Packet{Packet::kData, chunk_, w - chunk_, lap_ + w, nullptr});
            chunk_ = w;
        }
        limit = ring_ + streamLimit(w, limitFor(w));
    }

    // Hilo del juego: el puntero llegó al límite. Publica y deja espacio libre
    // (volviendo al principio del anillo si hace falta), esperando al hilo GX.
    void overflow(uint8_t*& wp, uint8_t*& limit) {
        publish(wp, limit);
        size_t w = size_t(wp - ring_);
        if (w + kSlack + kMinRoom > size_) {
            // Saltar la cola: se libera cuando el hilo GX llegue a este paquete.
            push(Packet{Packet::kSkip, w, 0, lap_ + size_, nullptr});
            const uint64_t need = lap_ + kSlack + kMinRoom;  // lo consumido de esta vuelta
            waitReleased(need);
            lap_ += size_;
            w = 0;
            chunk_ = 0;
            wp = ring_;
            stats_.wraps++;
        } else if (lap_ + w + kSlack + kMinRoom > size_) {
            // Lo libre por delante acaba en bytes que el hilo GX no ha procesado.
            waitReleased(lap_ + w + kSlack + kMinRoom - size_);
        }
        limit = ring_ + streamLimit(w, limitFor(w));
    }

    // Hilo del juego: espera a que el hilo GX procese todo lo publicado
    // (draw done bloqueante, lectura del token del PE).
    void sync(uint8_t*& wp, uint8_t*& limit, int reason = 0) {
        publish(wp, limit);
        stats_.syncs++;
        reason = reason < 0 || reason > 3 ? 0 : reason;
        stats_.syncByReason[reason]++;
        const uint64_t before = stats_.waitNs;
        waitProcessed(published_);
        stats_.syncWaitNs[reason] += stats_.waitNs - before;
    }

    // Hilo del juego, al copiar el cuadro al XFB: como mucho un cuadro de
    // comandos sin procesar.
    void frame(uint8_t*& wp, uint8_t*& limit) {
        publish(wp, limit);
        stats_.frames++;
        waitProcessed(prevFrame_);
        prevFrame_ = published_;
    }

    // Hilo del juego: una operación que debe correr en el hilo GX, en orden.
    void op(uint8_t*& wp, uint8_t*& limit, Op fn) {
        publish(wp, limit);
        push(Packet{Packet::kOp, 0, 0, 0, fn});
    }

    Stats takeStats() {
        Stats s = stats_;
        s.carries = carries_.exchange(0);
        stats_ = Stats{};
        return s;
    }

    // Pruebas: detiene el hilo GX después de procesar lo publicado.
    void stop() {
        if (!running_) return;
        {
            std::lock_guard<std::mutex> lock(mutex_);
            stop_ = true;
        }
        workCv_.notify_one();
        worker_.join();
        running_ = false;
    }

    uint64_t processedPackets() {
        std::lock_guard<std::mutex> lock(mutex_);
        return processed_;
    }

private:
    struct Packet {
        enum Kind { kData, kSkip, kOp } kind;
        size_t off, len;
        uint64_t releaseTo;  // posición lógica que queda libre al terminarlo (0: no cambia)
        Op fn;
    };

    static size_t streamLimit(size_t w, size_t limit) { return limit < w + kStream ? limit : w + kStream; }

    // Límite físico de escritura desde w: hasta el final del anillo o hasta
    // los bytes que el hilo GX todavía no libera, menos el margen.
    size_t limitFor(size_t w) {
        const uint64_t released = released_.load(std::memory_order_acquire);
        const uint64_t freeEnd = released + size_;  // primera posición lógica ocupada
        uint64_t end = lap_ + size_;
        if (freeEnd < end) end = freeEnd;
        const uint64_t phys = end - lap_;
        if (phys < w + kSlack) return w;  // sin espacio: el próximo byte desborda
        return size_t(phys - kSlack);
    }

    void push(const Packet& p) {
        {
            std::lock_guard<std::mutex> lock(mutex_);
            queue_.push_back(p);
            published_++;
        }
        stats_.packets++;
        workCv_.notify_one();
    }

    void waitReleased(uint64_t logical) {
        if (released_.load(std::memory_order_acquire) >= logical) return;
        const auto t0 = std::chrono::steady_clock::now();
        std::unique_lock<std::mutex> lock(mutex_);
        doneCv_.wait(lock, [&] { return released_.load(std::memory_order_acquire) >= logical; });
        stats_.waitNs += uint64_t(std::chrono::duration_cast<std::chrono::nanoseconds>(
                                      std::chrono::steady_clock::now() - t0).count());
    }

    void waitProcessed(uint64_t count) {
        std::unique_lock<std::mutex> lock(mutex_);
        if (processed_ >= count) return;
        const auto t0 = std::chrono::steady_clock::now();
        doneCv_.wait(lock, [&] { return processed_ >= count; });
        stats_.waitNs += uint64_t(std::chrono::duration_cast<std::chrono::nanoseconds>(
                                      std::chrono::steady_clock::now() - t0).count());
    }

    void consume(const uint8_t* data, size_t len) {
        if (carry_.empty()) {
            const size_t used = process_(data, len);
            if (used < len) carry_.assign(data + used, data + len);
            return;
        }
        carries_.fetch_add(1, std::memory_order_relaxed);
        joined_.assign(carry_.begin(), carry_.end());
        joined_.insert(joined_.end(), data, data + len);
        carry_.clear();
        const size_t used = process_(joined_.data(), joined_.size());
        if (used < joined_.size()) carry_.assign(joined_.begin() + long(used), joined_.end());
    }

    void run() {
        if (init_) init_();
        for (;;) {
            Packet p;
            {
                std::unique_lock<std::mutex> lock(mutex_);
                workCv_.wait(lock, [&] { return !queue_.empty() || stop_; });
                if (queue_.empty()) return;
                p = queue_.front();
                queue_.pop_front();
            }
            if (p.kind == Packet::kData) consume(ring_ + p.off, p.len);
            else if (p.kind == Packet::kOp && p.fn) p.fn();
            {
                std::lock_guard<std::mutex> lock(mutex_);
                if (p.releaseTo) released_.store(p.releaseTo, std::memory_order_release);
                processed_++;
            }
            doneCv_.notify_all();
        }
    }

    uint8_t* ring_ = nullptr;
    size_t size_ = 0;
    Process process_ = nullptr;
    ThreadInit init_ = nullptr;
    bool running_ = false;

    // Solo el hilo del juego.
    size_t chunk_ = 0;      // inicio físico de lo no publicado
    uint64_t lap_ = 0;      // posición lógica del byte físico 0 en esta vuelta
    uint64_t prevFrame_ = 0;
    Stats stats_;

    // Solo el hilo GX.
    std::vector<uint8_t> carry_, joined_;

    // Compartido.
    std::mutex mutex_;
    std::condition_variable workCv_, doneCv_;
    std::deque<Packet> queue_;
    uint64_t published_ = 0, processed_ = 0;
    std::atomic<uint64_t> released_{0};
    std::atomic<uint64_t> carries_{0};
    bool stop_ = false;
    std::thread worker_;
};

// Nunca se destruye: al salir del juego el hilo GX sigue vivo y un
// std::thread unible en un destructor estático cerraría con std::terminate.
inline Pipe& pipe() {
    static Pipe* p = new Pipe;
    return *p;
}

inline bool active() { return pipe().running(); }

}  // namespace ss_gxhilo
