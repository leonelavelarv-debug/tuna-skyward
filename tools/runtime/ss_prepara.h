#pragma once
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstring>
#include <vector>
#include "port/port.h"

// Paso 8. Medición desde la publicación en GX hasta la toma por el presentador.
// La configuración es común, pero el trabajo efectivo viaja con cada cuadro.
namespace ss_prepara {
inline std::atomic<bool> measuring{false};

// Índice local al constructor. Nunca retiene punteros a los datos del cuadro.
// Cada entrada ocupa 16 bytes. Al agotarse los sondeos usa el índice original.
struct Index {
    struct Cell { uint64_t key; uint32_t base; uint16_t words, stamp; };
    static constexpr unsigned count=1024;
    Cell cells[count]{};
    uint16_t stamp=0;
    void next() {
        if (++stamp==0) {
            for (auto& c:cells) c.stamp=0;
            stamp=1;
        }
    }
    bool add(uint64_t key,const float* src,size_t vecs,std::vector<float>& data,uint32_t& base) {
        if (!stamp || !vecs || vecs>UINT16_MAX/4) return false;
        const auto first=uint32_t(key^(key>>32))&(count-1);
        const size_t n=vecs*4;
        for (unsigned p=0;p<8;++p) {
            auto& c=cells[(first+p)&(count-1)];
            if (c.stamp!=stamp) {
                base=uint32_t(data.size()/4);
                data.insert(data.end(),src,src+n);
                c={key,base,uint16_t(n),stamp};
                return true;
            }
            if (c.key==key && c.words==n &&
                !std::memcmp(data.data()+size_t(c.base)*4,src,n*sizeof(float))) {
                base=c.base;
                return true;
            }
        }
        return false;
    }
};

struct Sample {
    bool fast=false;
    uint32_t bp=0,tex=0,xf=0,states=0;
    int64_t built=0;
};

// Escribe solo el presentador bajo el mismo traspaso de propiedad que usa
// Renderer::update. La valla de reutilización está incluida en la subida.
struct Window {
    unsigned n=0, fast=0, attempts=0, used=0, invalid=0;
    uint64_t bp=0,tex=0,xf=0,states=0;
    int64_t toRequest=0,queue=0,build=0,upload=0,deliver=0,age=0,copy=0,pre=0,early=0;
    template<class Times,class Part>
    void take(const Sample& s,const Times& t,const Part& d,int64_t pub,int64_t now) {
        ++n;
        fast+=s.fast;
        bp+=s.bp; tex+=s.tex; xf+=s.xf; states+=s.states;
        if (pub<=0 || t.request<pub || t.begin<t.request || s.built<t.begin ||
            t.end<s.built || t.ready<t.end || now<t.ready || t.failed ||
            (d.bytes && (d.begin<=0 || d.end<d.begin || d.end>t.begin || d.copy<0)) ||
            (d.used && (!d.bytes || !s.fast))) { ++invalid; return; }
        toRequest+=t.request-pub;
        queue+=t.begin-t.request;
        build+=s.built-t.begin;
        upload+=t.end-s.built;
        deliver+=t.ready-t.end;
        age+=now-pub;
        if (d.bytes) {
            ++attempts;
            copy+=d.copy;
            pre+=d.end-d.begin;
            if (d.used) {
                ++used;
                early+=std::max<int64_t>(0,std::min(d.end,pub)-d.begin);
            }
        }
    }
    void report(unsigned step,unsigned route,double present,double swap) {
        const double ms=1e6*std::max(1u,n);
        port_log("[ss-prepara] paso=%u ruta=%u cuadros=%u rapidos=%u intentos=%u usados=%u invalidos=%u "
                 "publicar_ms=%.3f cola_ms=%.3f construir_ms=%.3f subir_ms=%.3f entregar_ms=%.3f edad_ms=%.3f "
                 "copia_ms=%.3f previo_ms=%.3f antes_ms=%.3f presentar_ms=%.3f swap_ms=%.3f "
                 "bp=%llu tex=%llu xf=%llu estados=%llu",
                 step,route,n,fast,attempts,used,invalid,toRequest/ms,queue/ms,build/ms,upload/ms,
                 deliver/ms,age/ms,copy/ms,pre/ms,early/ms,present,swap,
                 (unsigned long long)bp,(unsigned long long)tex,(unsigned long long)xf,(unsigned long long)states);
        *this={};
    }
};
inline Window window;
}
