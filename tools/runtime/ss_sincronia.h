#pragma once
#include "gx_record.h"
#include "port/port.h"
#include <algorithm>
#include <atomic>
#include <cstring>
#include <cstdint>
#include <memory>

// SOUP01. Un único bloque de comandos en vuelo. El hilo GX termina de
// grabar sobre su propio Frame, que no se comparte hasta la copia XFB.
namespace ss_sinc {
constexpr size_t maxWords=256*1024, maxMeshes=512;
using Submit=void(*)(const gpu::Frame&,uint64_t);
inline std::atomic<Submit> submit{nullptr};
inline std::atomic<bool> enabled{false};

struct Recorder {
    size_t at=0;
    void next(const gpu::Frame& previous) {
        at=0;
        if (!enabled.load(std::memory_order_relaxed) || !previous.xfbCopies ||
            previous.verts.size()<65536 || previous.cmds.size()<4096) return;
        // Tomar el primer límite entre dibujos después del 55 % de los
        // comandos del cuadro anterior. Dejar margen para listas largas.
        at=std::min(maxWords*3/4,previous.cmds.size()*55/100);
    }
    void checkpoint(const gpu::Frame& src,uint64_t number) {
        if (!at || src.cmds.size()<at) return;
        at=0;
        if (src.xfbCopies || src.cmds.size()>maxWords || src.ssIndices.size()>maxMeshes ||
            !enabled.load(std::memory_order_relaxed)) return;
        if (const auto send=submit.load(std::memory_order_acquire)) send(src,number);
    }
};

struct Detail {
    int64_t copy=0,begin=0,end=0;
    unsigned bytes=0;
    bool used=false;
};
struct Part {
    gpu::Frame f{};
    Detail timing{};
    uint32_t ordinal=0;
    bool ready=false;
    Part() {
        f.cmds.reserve(maxWords);
        f.ssIndices.reserve(maxMeshes);
    }
    bool snapshot(const gpu::Frame& src,uint64_t number) {
        ready=false;
        ordinal=0;
        timing={};
        if (!number || src.xfbCopies || src.cmds.empty() || src.cmds.size()>maxWords ||
            src.ssIndices.size()>maxMeshes) return false;
        const auto t=port_host_time_ns();
        f.number=number;
        std::memcpy(f.startBp,src.startBp,sizeof(f.startBp));
        std::memcpy(f.startTevReg,src.startTevReg,sizeof(f.startTevReg));
        std::memcpy(f.startTevKonst,src.startTevKonst,sizeof(f.startTevKonst));
        std::memcpy(f.startXfRegs,src.startXfRegs,sizeof(f.startXfRegs));
        std::memcpy(f.startXfMem,src.startXfMem,sizeof(f.startXfMem));
        f.cmds.resize(src.cmds.size());
        std::memcpy(f.cmds.data(),src.cmds.data(),src.cmds.size()*sizeof(uint32_t));
        f.ssIndices=src.ssIndices;  // referencias fuertes a las mallas inmutables
        timing.bytes=unsigned(f.cmds.size()*sizeof(uint32_t));
        timing.copy=port_host_time_ns()-t;
        return true;
    }
    bool matches(const gpu::Frame& full) const {
        return ready && full.number==f.number && full.xfbCopies && !f.cmds.empty() &&
            full.cmds.size()>=f.cmds.size() && full.ssIndices.size()>=f.ssIndices.size() &&
            !std::memcmp(f.startBp,full.startBp,sizeof(f.startBp)) &&
            !std::memcmp(f.startTevReg,full.startTevReg,sizeof(f.startTevReg)) &&
            !std::memcmp(f.startTevKonst,full.startTevKonst,sizeof(f.startTevKonst)) &&
            !std::memcmp(f.startXfRegs,full.startXfRegs,sizeof(f.startXfRegs)) &&
            !std::memcmp(f.startXfMem,full.startXfMem,sizeof(f.startXfMem)) &&
            std::equal(f.ssIndices.begin(),f.ssIndices.end(),full.ssIndices.begin()) &&
            !std::memcmp(f.cmds.data(),full.cmds.data(),f.cmds.size()*sizeof(uint32_t));
    }
    void release() {
        f.ssIndices.clear();
        f.cmds.clear();
        ready=false;
    }
};

// Bajo workLock se transfiere la propiedad. La copia y la preparación
// ocurren fuera del candado. Un pedido completo siempre tiene prioridad.
struct Slot {
    std::unique_ptr<Part> free,queued;
    bool idle=false;
    std::unique_ptr<Part> claim(bool empty,uint64_t last,uint64_t id) {
        if (!idle || !empty || id!=last+1 || !free) return {};
        return std::move(free);
    }
    bool enqueue(std::unique_ptr<Part> block,bool empty,uint64_t last) {
        if (!idle || !empty || block->f.number!=last+1 || queued) {
            block->release();
            free=std::move(block);
            return false;
        }
        queued=std::move(block);
        return true;
    }
    void cancel() {
        if (queued) {
            queued->release();
            free=std::move(queued);
        }
    }
};

// Solo el hilo de presentación escribe los acumuladores. Cada Prepared
// lleva sus tiempos hasta que update() se hace cargo del cuadro.
struct Stats {
    unsigned frames=0, attempts=0, used=0, invalid=0, late=0;
    uint64_t bytes=0;
    int64_t copy=0, pre=0, before=0, queued=0, tail=0, lateNs=0;
    unsigned probes=0;
    int64_t phase[6]{};
    void take(const Detail& d,int64_t request,int64_t begin,int64_t ready,int64_t lastEnd) {
        ++frames;
        if (request<=0 || begin<request || ready<begin) { ++invalid; return; }
        queued+=begin-request;
        tail+=ready-request;
        if (lastEnd>0 && request>lastEnd) {
            ++late;
            lateNs+=request-lastEnd;
        }
        if (!d.bytes) return;
        ++attempts;
        if (d.end<d.begin || d.begin<=0 || d.end>begin || d.copy<0) { ++invalid; return; }
        pre+=d.end-d.begin;
        bytes+=d.bytes;
        copy+=d.copy;
        if (d.used) {
            ++used;
            before+=std::max<int64_t>(0,std::min(request,d.end)-d.begin);
        }
    }
    void report(unsigned route) {
        const double n=1e6*std::max(1u,frames), p=1e6*std::max(1u,probes);
        port_log("[ss-sinc] ruta=%u cuadros=%u intentos=%u usados=%u invalidos=%u tarde=%u cmd_KiB=%.2f copia_ms=%.3f previo_ms=%.3f antes_ms=%.3f cola_ms=%.3f pedido_listo_ms=%.3f tarde_ms=%.3f",
                 route,frames,attempts,used,invalid,late,bytes/(1024.0*std::max(1u,attempts)),
                 copy/n,pre/n,before/n,queued/n,tail/n,lateNs/n);
        port_log("[ss-sinc-152] muestras=%u fbo_ms=%.3f invalidar_ms=%.3f estado_ms=%.3f uniformes_ms=%.3f texturas_ms=%.3f dibujo_ms=%.3f",
                 probes,phase[0]/p,phase[1]/p,phase[2]/p,phase[3]/p,phase[4]/p,phase[5]/p);
        *this={};
    }
};
inline Stats stats;
struct Probe {
    int64_t t=0;
    explicit Probe(bool active) {
        if (active) { ++stats.probes; t=port_host_time_ns(); }
    }
    void mark(unsigned i) {
        if (!t) return;
        auto now=port_host_time_ns();
        stats.phase[i]+=now-t;
        t=now;
    }
};
}
