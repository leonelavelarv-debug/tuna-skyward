#pragma once
#include "ss_cs.h"
#include "ss_sincronia.h"
#include "ss_prepara.h"
#include "ss_datos.h"
#include <atomic>
#include <utility>

namespace ss_flujo {
// El hilo principal lleva los contadores salvo las comunicaciones atómicas
// con el productor y el preparador. Nunca se consulta GL desde el juego.
struct Gate {
    std::atomic<bool> open{false};
    std::atomic<uint64_t> ticket{0}, last{0};
    std::atomic<unsigned> grants{0}, checks{0};
    void close() {
        open.store(false);
        ticket.store(0);
    }
    // Con workLock tomado, sólo se protege una petición ya aceptada.
    bool reserve(uint64_t id, bool free) {
        if (!free || !id || !open.load()) return false;
        ticket.store(id);
        return true;
    }
    int lag(uint64_t published,uint64_t rendered) {
        if (published<=rendered) return 0;
        const uint64_t n=published-rendered;
        if (n!=1 || !open.load()) return int(n);
        ++checks;
        if (ticket.load()!=published) return 1;
        if (last.exchange(published)!=published) ++grants;
        // Únicamente este cuadro en tránsito admite un sucesor. En cuanto
        // se publica el siguiente, n>=2 y se conserva el freno normal.
        return 0;
    }
};
inline Gate gate;
inline std::atomic<bool> narrow{false};
inline bool equals(const char* k,const char* v) {
    const char* a=std::getenv(k);
    return a && !std::strcmp(a,v);
}
inline unsigned requested() {
    const char* p=std::getenv("TUNA_SS_FLUJO");
    const bool data=p && !std::strcmp(p,"11");
    const bool prep=data || (p && !std::strcmp(p,"10"));
    if (!prep && (!p || *p<'1' || *p>'9' || p[1])) return 0;
    if ((prep || *p>='6') && (equals("TUNA_UPLOAD_WORKER","0") || equals("TUNA_CUT_AT_COPY","0") ||
                     !equals("TUNA_SS_MENU","3"))) return 0;
    if (!equals("TUNA_SS_PRESENTA","1") || !equals("TUNA_SS_VBO","1") ||
        !equals("TUNA_SS_FILA","1") || !equals("TUNA_SS_TILES","1") ||
        !equals("TUNA_SS_FETCH","1") || !equals("TUNA_SS_LOTES","0") ||
        !equals("TUNA_SS_FRENO","1") || !equals("TUNA_SS_GXHILO","1") ||
        !equals("TUNA_SS_RES","100") || equals("TUNA_SYNC","0")) return 0;
    for (auto k:{"TUNA_SS_CS","TUNA_SS_MRT","TUNA_SS_COLA","TUNA_SS_POST",
                 "TUNA_SS_REGISTRO","TUNA_SS_XFB","TUNA_SS_PACK24","TUNA_SS_REGION",
                 "TUNA_SS_POSTFX","TUNA_SS_Z2","TUNA_SS_GPUTIEMPO"}) {
        const char* a=std::getenv(k);
        if (a && std::strcmp(a,"0")) return 0;
    }
    return data ? 11u : prep ? 10u : unsigned(*p-'0');
}
struct Window {
    uint64_t render=0, cpu=0, copy=0, thread=0, prepare=0, overlap=0, ready=0, fence=0;
    unsigned frames=0, eligible=0, targets=0, swapped=0, errors=0, samples=0;
    unsigned narrowFrames=0, probes=0, busy=0, completed=0, failed=0;
    unsigned direct=0, pairs=0, cold=0;
    unsigned rowFrames=0, tileHits=0, colorCalls=0;
    int64_t colorNs=0;
};
struct Trial {
    unsigned mode=0,step=0,budget=0;
    bool heavy=false;
    int64_t start=0,end=0;
    Window w;
    bool syncTrial() const { return mode==6 || mode==7; }
    bool times() const { return mode==10 || mode==11; }
    unsigned route() const {
        constexpr unsigned seq[]={0,1,3,2,2,3,1,0};
        // El control y cada variante ocupan dos posiciones simétricas.
        constexpr unsigned output[]={0,10,8,9,9,8,10,0};
        if (mode==11) return step==1 || step==2 ? 12 : 0;
        if (mode==10) return step==1 || step==2 ? 11 : 0;
        if (mode==9) return output[step];
        if (mode==8) return step==1 || step==2 ? 8 : 0;
        if (mode==7) return 6;
        if (mode==6) return step==1 || step==2 ? 6 : 0;
        if (mode==5) return step==1 || step==2 ? 3 : 0;
        return mode==4 ? seq[step] : mode;
    }
    bool usesEfb() const {
        return (mode==8 || mode==9) && (route()==8 || route()==10);
    }
    bool usesXfb() const {
        return mode==9 && (route()==9 || route()==10);
    }
    void init() {
        *this={};
        gate.close();
        mode=requested();
        ss_sinc::stats={};
        ss_prepara::window={};
        ss_prepara::measuring.store(times());
        ss_datos::window={};
        ss_sinc::enabled.store(route()==6 || route()==11);
        narrow.store(route()==3);
        ss_datos::compact.store(route()==12);
        if (std::getenv("TUNA_SS_FLUJO"))
            port_log("[ss-flujo-inicio] modo=%u",mode);
    }
    // Se autoriza un pequeño adelanto durante los siguientes seis cuadros
    // sólo cuando PRESENTA acaba de esperar por falta de trabajo listo.
    void onWait(double elapsed) {
        if (route()==1 && heavy && elapsed>=0.001) {
            budget=6;
            gate.open.store(true);
        }
    }
    void take(const ss_cs::Times& t,int64_t now) {
        if (t.begin<=0 || t.end<t.begin || t.ready<t.end || now<t.ready) return;
        ++w.samples;
        w.prepare+=t.end-t.begin;
        w.ready+=now-t.ready;
        w.overlap+=std::max<int64_t>(0,std::min(t.end,end)-std::max(t.begin,start));
        w.fence+=t.fence;
        w.errors+=t.failed;
    }
    void finish(int64_t t,int64_t elapsed,int64_t cpuStart,unsigned before) {
        if (!mode) return;
        const auto cpuEnd=ss_cs::cpuTime();
        if (cpuStart && cpuEnd>=cpuStart) w.cpu+=cpuEnd-cpuStart;
        start=t; end=start+elapsed;
        ++w.frames;
        w.render+=elapsed;
        heavy=w.targets>before;
        w.eligible+=heavy;
        if (!heavy || route()!=1 || !budget || !--budget) {
            budget=0;
            gate.close();
        }
    }
    void report(uint64_t recorded=0) {
        if (!mode) return;
        gate.close();
        budget=0;
        heavy=false;
        const double frame=1e6*std::max(1u,w.frames),sample=1e6*std::max(1u,w.samples);
        port_log("[ss-flujo] modo=%u paso=%u ruta=%u cuadros=%u grabados=%llu aptos=%u copias=%u rotadas=%u i16_directos=%u fallos=%u render_ms=%.3f cpu_ms=%.3f copias_ms=%.3f cpu_copias_ms=%.3f",
                 mode,step,route(),w.frames,(unsigned long long)recorded,w.eligible,w.targets,w.swapped,w.narrowFrames,w.errors,
                 w.render/frame,w.cpu/frame,w.copy/frame,w.thread/frame);
        port_log("[ss-flujo-cola] muestras=%u consultas=%u permisos=%u preparar_ms=%.3f solape_ms=%.3f listo_ms=%.3f valla_ms=%.3f",
                 w.samples,gate.checks.exchange(0),gate.grants.exchange(0),w.prepare/sample,
                 w.overlap/sample,w.ready/sample,w.fence/sample);
        port_log("[ss-flujo-gpu] sondas=%u pendientes=%u terminadas=%u fallos=%u",
                 w.probes,w.busy,w.completed,w.failed);
        // Estas cifras corresponden al mismo intervalo que ss-presenta.
        // ss-fila y ss-render se reinician por separado cada 120 cuadros.
        port_log("[ss-flujo-efb] cuadros=%u con_fila=%u aciertos=%u color=%u color_ms=%.3f",
                 w.frames,w.rowFrames,w.tileHits,w.colorCalls,w.colorNs/frame);
        if (mode==8 || mode==9)
            port_log("[ss-directo] ruta=%u cuadros=%u candidatas=%u directas=%u pares=%u frias=%u",
                     route(),w.frames,w.targets,w.direct,w.pairs,w.cold);
        if (syncTrial()) ss_sinc::stats.report(route());
        if ((mode==4 || mode==5 || mode==6 || mode==8 || mode==9 || times()) && w.eligible)
            step=(step+1)%((mode==4 || mode==9) ? 8 : 4);
        ss_sinc::enabled.store(route()==6 || route()==11);
        narrow.store(route()==3);
        ss_datos::compact.store(route()==12);
        w={};
    }
};
inline Trial trial;

// Sólo las dos regiones RGBA8 observadas. No cambiar los destinos de
// profundidad, opacos por swizzle, parciales, protegidos o de la fila.
template<class Item>
inline bool target(const Item& it,int w,int h) {
    const auto* c=it.copy;
    if ((it.copyPixFmt&7)>1 || (c[1]&0xfffffu)!=(336u|(224u<<10)) ||
        (c[9]&0x78)!=0x60 || (c[9]&((1u<<9)|(1u<<14)|(1u<<15)))) return false;
    return (w==152 && h==85) || (w==42 && h==76);
}
// El mapa de copias conserva la identidad lógica y sus marcas de uso.
// Sólo se intercambia la pareja FBO/textura justo antes de sobrescribirla.
// 6*152*85 + 2*42*76 texeles. No se añade una reserva por dirección GX.
struct Bank {
    struct Slot { GLuint tex=0,fbo=0; };
    Slot slots[8]{};
    unsigned large=0,small=0;
    bool disabled=false;
    static void release(Slot& s) {
        if (s.fbo) glDeleteFramebuffers(1,&s.fbo);
        if (s.tex) glDeleteTextures(1,&s.tex);
        s={};
    }
    void destroy() { for (auto& s:slots) release(s); }
    bool allocate(Slot& s,int w,int h) {
        GLint binding=0,draw=0;
        glGetIntegerv(GL_TEXTURE_BINDING_2D,&binding);
        glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&draw);
        glGenTextures(1,&s.tex);
        glGenFramebuffers(1,&s.fbo);
        bool valid=s.tex && s.fbo;
        if (valid) {
            glBindTexture(GL_TEXTURE_2D,s.tex);
            glTexStorage2D(GL_TEXTURE_2D,1,GL_RGBA8,w,h);
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER,s.fbo);
            glFramebufferTexture2D(GL_DRAW_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,s.tex,0);
            valid=glCheckFramebufferStatus(GL_DRAW_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE;
        }
        glBindTexture(GL_TEXTURE_2D,GLuint(binding));
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER,GLuint(draw));
        if (!valid) {
            release(s);
            disabled=true;
        }
        return valid;
    }
    template<class Texture>
    bool rotate(Texture& dst) {
        if (disabled || dst.format!=GL_RGBA8 || !dst.tex || !dst.fbo) return false;
        unsigned i;
        if (dst.w==152 && dst.h==85) i=large++%6;
        else if (dst.w==42 && dst.h==76) i=6+small++%2;
        else return false;
        auto& alt=slots[i];
        if (!alt.tex && !allocate(alt,dst.w,dst.h)) return false;
        std::swap(dst.tex,alt.tex);
        std::swap(dst.fbo,alt.fbo);
        return true;
    }
};
// Muestra dispersa. Dos consultas con plazo cero, sin forzar el vaciado.
// Sólo dice si terminó el trabajo anterior entre las dos consultas.
struct Sample {
    GLsync sync=nullptr;
    int64_t start=0,cpu=0;
    void begin(Window& w,bool first) {
        if (first && w.frames%32==0) {
            sync=glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE,0);
            if (!sync) ++w.failed;
            else {
                ++w.probes;
                GLenum s=glClientWaitSync(sync,0,0);
                if (s==GL_TIMEOUT_EXPIRED) ++w.busy;
                else {
                    if (s==GL_WAIT_FAILED) ++w.failed;
                    glDeleteSync(sync);
                    sync=nullptr;
                }
            }
        }
        ++w.targets;
        cpu=ss_cs::cpuTime();
        start=port_host_time_ns();
    }
    void finish(Window& w) {
        w.copy+=port_host_time_ns()-start;
        auto end=ss_cs::cpuTime();
        if (cpu && end>=cpu) w.thread+=end-cpu;
        if (sync) {
            GLenum s=glClientWaitSync(sync,0,0);
            if (s==GL_ALREADY_SIGNALED || s==GL_CONDITION_SATISFIED) ++w.completed;
            else if (s==GL_WAIT_FAILED) ++w.failed;
            glDeleteSync(sync);
            sync=nullptr;
        }
    }
};
} // namespace ss_flujo
