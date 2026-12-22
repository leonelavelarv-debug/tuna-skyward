"""Paso 6 sobre el runtime del paso 5. Se exige una única ancla por cambio."""
BLOCK='''            // Paso 6. La copia usa el color de este píxel en el propio EFB.
            // Los dibujos intermedios, incluso si parecen triviales, son barreras.
            if (ssFlow.mode==8 && ssFlow.route()==8 && ssDirecto.one.id &&
                ssFlat && !gTunaDebugView && !gTunaCaptureFrames && !ssInRow &&
                !cached && !ssBatches && !ssCompute && cur==&efb && cur->color && cur->fbo &&
                cur->width==640 && cur->height==528 && phase==ss_render::Color) {
                auto candidate=[&](const Item& op,unsigned ordinal) {
                    return op.type==IT_COPY && ssPlan.at(ordinal)==ss_copies::Write &&
                        (op.copy[3]&ss_copies::mask) && op.copyPixFmt==it.copyPixFmt &&
                        ss_flujo::target(op,1+(op.copy[2]&1023),1+((op.copy[2]>>10)&1023)) &&
                        !isKeptEfbCopy((op.copy[3]&ss_copies::mask)<<5);
                };
                if (candidate(it,ssOrdinal-1)) {
                    auto& counts=ssFlow.w;
                    ss_directo::Dest dest[2]{};
                    CopyTex* out[2]{};
                    unsigned count=0;
                    for (unsigned i=0;i<2;++i) {
                        if (i && (!ssDirecto.two.id || (it.copy[9]&ss_copies::clear) ||
                            ssIndex+1>=items.size() || !candidate(items[ssIndex+1],ssOrdinal))) break;
                        const auto& op=items[ssIndex+i];
                        const u32 key=op.copy[3]&ss_copies::mask;
                        const int w=1+(op.copy[2]&1023),h=1+((op.copy[2]>>10)&1023);
                        auto p=copies.find(copyKey(copySlot,key<<5));
                        // Nunca sustituir el almacenamiento de una dirección activa.
                        // Los destinos nuevos o redimensionados siguen el camino normal.
                        if (p==copies.end() || !p->second.tex || !p->second.fbo ||
                            p->second.format!=GL_RGBA8 || p->second.w!=w || p->second.h!=h ||
                            p->second.tex==cur->color || p->second.tex==cur->depth) break;
                        const ss_directo::Dest d{p->second.tex,key,w,h};
                        if (i && !ss_directo::independent(dest[0],d)) break;
                        dest[i]=d;
                        out[i]=&p->second;
                        ++count;
                    }
                    if (count) {
                        ss_flujo::Sample watch;
                        watch.begin(counts,counts.targets==ssBefore);
                        // Una copia ordinaria adyacente puede haber dejado otro FBO.
                        glBindFramebuffer(GL_FRAMEBUFFER,cur->fbo);
                        auto& pipe=count==2 ? ssDirecto.two : ssDirecto.one;
                        pipe.draw(copyVao,336,cur->height-225,!(it.copyPixFmt&7),dest[0],dest[1]);
                        for (unsigned j=0;j<count;++j) out[j]->frame=this->cur->number;
                        ssIndex+=count-1;
                        ssOrdinal+=count-1;
                        counts.targets+=count-1;
                        counts.direct+=count;
                        counts.pairs+=count-1;
                        const Item& last=items[ssIndex];
                        if (last.copy[9]&ss_copies::clear)
                            doCopy(last,*cur,r,false,false,false,nullptr,true);
                        watch.finish(counts);
                        ss_copies::stats.issued+=count;
                        ss_render::profile.calls[phase]+=count;
                        ss_render::profile.ns[phase]+=port_host_time_ns()-ssCopyStart;
                        ssGroupNext=nullptr;
                        ssSegment={};
                        lastProgram=lastVao=~0u;
                        gs.forget();
                        continue;
                    }
                    ++counts.cold;
                }
            }
'''
ANCHOR='            if (ssCompute && !ssInRow && !cached && action==ss_copies::Write &&'
EDITS={
    'gl_renderer.cpp':(
        ('#include "ss_flujo.h"', '#include "ss_flujo.h"\n#include "ss_efb_directo.h"'),
        ('    ss_flujo::Bank ssBank;', '    ss_flujo::Bank ssBank;\n    ss_directo::Pipeline ssDirecto;'),
        ('    ss_flujo::trial.init();', '''    ss_flujo::trial.init();
    if (ss_flujo::trial.mode==8 &&
        !ssDirecto.init(ss_efb::fetch.enabled() ? ss_efb::fetch.api : "ninguna",
                        copyVao,kCopyVs,compileShader,linkProgram)) {
        ss_flujo::trial.mode=0;
        port_log("[ss-directo] prueba no superada, se conserva la copia habitual");
    }'''),
        (ANCHOR,BLOCK+ANCHOR)),
    'host.cpp':(
        ('        if (t - statT >= 10.0) {','        if (t - statT >= (ss_flujo::trial.mode==8 ? 5.0 : 10.0)) {'),)
}

def patch(files,reverse=False):
    result=files.copy()
    for name,edits in EDITS.items():
        s=files[name]
        for old,new in edits:
            a,b=(new,old) if reverse else (old,new)
            if s.count(a)!=1 or (not reverse and b in s):
                raise ValueError(f'Paso 6 incompleto o copia desconocida de {name} en {old.strip()[:64]}')
            s=s.replace(a,b)
        result[name]=s
    return result
