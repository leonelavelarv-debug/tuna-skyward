#pragma once
#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include "port/port.h"
#include "ss_postfx.h"

namespace ss_copies {
inline unsigned flags() {
    static const unsigned mode=[] {
        const char* e=std::getenv("TUNA_SS_COPIAS");
        return e && *e>='0' && *e<='7' && !e[1] ? unsigned(*e-'0') : 7u;
    }();
    return mode;
}
constexpr unsigned xfb=1u<<14, clear=1u<<11, mask=0xffffffu;
inline unsigned batches() {
    static const unsigned value=[] {
        const char* e=std::getenv("TUNA_SS_LOTES");
        return e && *e>='0' && *e<='7' && !e[1] ? unsigned(*e-'0') : 7u;
    }();
    return value;
}

// Solo el modo RGBA8, sin reducción, en las dos regiones medidas a escala 1.
template<class Item>
bool direct(const Item& it,unsigned bits,int width,int height) {
    const auto* c=it.copy;
    if (!(bits&6) || width!=640 || height!=528 || (c[9]&(xfb|(1u<<9)|(1u<<15))) ||
        (c[9]&0x78)!=0x60) return false;
    const unsigned x=c[1]&1023,y=(c[1]>>10)&1023;
    const unsigned w=(c[2]&1023)+1,h=((c[2]>>10)&1023)+1;
    if ((bits&2) && (it.copyPixFmt&7)==1 && x==336 && y==224 && w==152 && h==85) return true;
    return (bits&4) && !(it.copyPixFmt&7) && y==456 && w==32 && h==32 && x<=608 && !(x%32);
}

// El shader de formato 4 entrega RGB sin reducción de precisión y alfa 1.
// Limitar la prueba a las dos regiones observadas y al EFB sin escala.
inline unsigned postMode() {
    static const unsigned value=[] {
        const char* v=std::getenv("TUNA_SS_POST");
        return v && v[0]>='0' && v[0]<='2' && !v[1] ? unsigned(v[0]-'0') : 0u;
    }();
    return value;
}
template<class Item>
bool largePost(const Item& it,int width,int height) {
    const auto* c=it.copy;
    if (width!=640 || height!=528 || (it.copyPixFmt&7)!=1 ||
        (c[9]&(xfb|(1u<<9)|(1u<<15))) || (c[9]&0x78)!=0x40) return false;
    const unsigned w=(c[2]&1023)+1;
    return (c[1]&0xfffffu)==(58u<<10) && ((c[2]>>10)&1023)==339 &&
           (w==600 || w==608);
}

struct Segment {
    unsigned draws=0,programs=0,triangles=0,last=0;
};
struct Trace {
    int64_t bound=0,ready=0,submitted=0;
    bool postFx=false;
};
enum Action : uint8_t { Write, Dead, Reuse };

// Una ejecución completa en vista plana. Solo se guarda el índice de la
// última escritura real de cada destino. Una colisión pierde una oportunidad,
// nunca convierte dos direcciones distintas en el mismo destino.
struct Plan {
    static constexpr unsigned limit=128;
    Action actions[limit]{};
    Action at(unsigned n) const { return n<limit ? actions[n] : Write; }

    template<class Items,class Type,class Kept>
    void prepare(const Items& items,Type draw,Type copy,unsigned mode,Kept kept) {
        std::fill_n(actions,limit,Write);
        if (!(mode&3)) return;
        struct Entry {
            size_t item;
            unsigned ordinal, version;
            bool read;
        };
        Entry last[64]{};
        auto slot=[&](uint32_t key)->Entry& { return last[(key*2654435761u)>>26]; };
        unsigned version=1, n=0, pf=~0u;
        for (size_t i=0;i<items.size();++i) {
            const auto& it=items[i];
            if (it.type!=draw && it.type!=copy) {
                std::fill_n(last,64,Entry{});
                continue;
            }
            // Incluso una transición sin dibujo puede reinterpretar todo el color.
            if (pf!=it.copyPixFmt) { pf=it.copyPixFmt; ++version; }
            if (it.type==draw) {
                if (it.colorMask) ++version; // incluye escrituras de solo alfa
                for (unsigned u=0;u<8;++u) {
                    if (!(it.texMask&(1u<<u))) continue;
                    const auto tr=it.tex[u];
                    if (tr!=~0u && (tr&0x80000000u)) slot(tr&mask).read=true;
                }
                continue;
            }
            if (n==limit) break;
            const unsigned here=n++;
            const auto* cp=it.copy;
            if (cp[9]&xfb) {
                std::fill_n(last,64,Entry{});
                continue;
            }
            const unsigned key=cp[3]&mask;
            auto& e=slot(key);
            const bool clears=cp[9]&clear;
            if ((pf&7)==3 || kept(key<<5)) {
                e={};
                if (clears) ++version;
                continue;
            }
            if (e.version) {
                const auto& old=items[e.item];
                if ((old.copy[3]&mask)==key) {
                    if ((mode&2) && !clears && version==e.version &&
                        cp[1]==old.copy[1] && cp[2]==old.copy[2] && cp[9]==old.copy[9]) {
                        actions[here]=Reuse;
                        continue; // conserva las lecturas de la escritura original
                    }
                    if ((mode&1) && !e.read) actions[e.ordinal]=Dead;
                }
            }
            // Un borrado siempre se ejecuta y nunca sirve como fuente reutilizable.
            if (clears) { ++version; e={}; }
            else e={i,here,version,false};
        }
    }
};

// Perfil por número de copia, dirección, región y conversión. Tabla fija,
// sin reservas en el bucle de dibujo ni esperas adicionales de GPU.
struct Stats {
    struct Row {
        unsigned ordinal,key,tl,wh,ctrl,pf,count;
        int64_t sum,peak;
        int64_t bind=0,setup=0,send=0,tail=0;
        uint64_t draws=0,programs=0,triangles=0;
        unsigned direct=0,last=0;
    };
    Row rows[256]{};
    unsigned frames=0,dead=0,reused=0,grouped=0,issued=0,overflow=0;
    int64_t planning=0;
    unsigned tiles=0,post=0,keptState=0;
    unsigned large600=0,large608=0,largeBlits=0;
    int64_t largeTime=0;
    bool alternate=false;
    bool postBlit() const {
        return postMode()==1 || (postMode()==2 && alternate);
    }
    template<class Item>
    void record(unsigned ordinal,const Item& it,int64_t start,int64_t ns,
                const Segment& seg,const Trace& trace,bool blit,bool large=false) {
        if (large) {
            ++((it.copy[2]&1023)==599 ? large600 : large608);
            largeBlits+=unsigned(blit);
            largeTime+=ns;
        } else if (blit) {
            if (it.copyPixFmt&7) ++post; else ++tiles;
        }
        ++issued;
        const auto* cp=it.copy;
        unsigned key=cp[3]&mask;
        unsigned h=(ordinal*31u+key+cp[2]*7u)&255u;
        for (unsigned probe=0;probe<16;++probe) {
            Row& row=rows[(h+probe)&255u];
            if (!row.count) row={ordinal,key,cp[1],cp[2],cp[9],it.copyPixFmt,0,0,0};
            if (row.ordinal!=ordinal || row.key!=key || row.tl!=cp[1] ||
                row.wh!=cp[2] || row.ctrl!=cp[9] || row.pf!=it.copyPixFmt) continue;
            ++row.count;
            row.sum+=ns;
            if (ns>row.peak) { row.peak=ns; row.last=seg.last; }
            row.draws+=seg.draws;
            row.triangles+=seg.triangles;
            row.programs+=seg.programs;
            row.direct+=blit;
            row.bind+=trace.bound-start;
            row.setup+=trace.ready-trace.bound;
            row.send+=trace.submitted-trace.ready;
            row.tail+=start+ns-trace.submitted;
            return;
        }
        ++overflow;
    }
    void finish() {
        if (++frames<120) return;
        port_log("[ss-copias] modo=%u n=%u color=%u omitidas=%u reutilizadas=%u agrupadas=%u plan_ms=%.3f sin_detalle=%u",
                 flags(),frames,issued,dead,reused,grouped,planning/(1e6*frames),overflow);
        port_log("[ss-lotes] modo=%u n=%u blit32=%u blit152=%u estado_conservado=%u",
                 batches(),frames,tiles,post,keptState);
        port_log("[ss-post] modo=%u ruta=%u n=%u w600=%u w608=%u blits=%u cuadro_ms=%.3f",
                 postMode(),unsigned(postBlit()),frames,large600,large608,largeBlits,largeTime/(1e6*frames));
        // Cambiar solo al cerrar un bloque con trabajo. Los menús sin
        // posprocesado no consumen una fase de la comparación.
        if (postMode()==2 && (large600 || large608)) alternate=!alternate;
        large600=large608=largeBlits=0;
        largeTime=0;
        for (unsigned rank=1;rank<=3;++rank) {
            auto* r=std::max_element(rows,rows+256,[](const Row& a,const Row& b){return a.sum<b.sum;});
            if (!r->count || !r->sum) break;
            port_log("[ss-copia] top=%u copia=%u dst=%06x origen=%u,%u tam=%ux%u mitad=%u fmt=%x pf=%u n=%u cuadro_ms=%.3f media_ms=%.3f pico_ms=%.3f",
                     rank,r->ordinal,r->key,r->tl&1023,(r->tl>>10)&1023,(r->wh&1023)+1,((r->wh>>10)&1023)+1,
                     (r->ctrl>>9)&1,((r->ctrl>>4)&7)|(r->ctrl&8),r->pf&7,r->count,
                     r->sum/(1e6*frames),r->sum/(1e6*r->count),r->peak/1e6);
            const double unit=1.0/(r->count*1e6);
            port_log("[ss-tramo] top=%u dst=%06x blits=%u lotes=%.2f triangulos=%.1f programas=%.2f ultimo_GL_pico=%u "
                     "destino_ms=%.3f estado_ms=%.3f envio_ms=%.3f cierre_ms=%.3f",
                     rank,r->key,r->direct,double(r->draws)/r->count,double(r->triangles)/r->count,
                     double(r->programs)/r->count,r->last,r->bind*unit,r->setup*unit,r->send*unit,r->tail*unit);
            r->sum=0;
        }
        std::fill_n(rows,256,Row{});
        frames=dead=reused=grouped=issued=overflow=0;
        tiles=post=keptState=0;
        planning=0;
    }
};
inline Stats stats;
} // namespace ss_copies
