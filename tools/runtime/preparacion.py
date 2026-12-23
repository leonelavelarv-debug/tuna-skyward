"""Paso 8. Preparación de estados GX y marcas de tiempo por cuadro."""
EDITS={
    'gx_record.h': (
        ('    uint64_t number = 0;', '''    int64_t ssPublishedNs = 0;
    uint64_t number = 0;'''),
    ),
    'gx_recorder.cpp': (
        ('#include "ss_sincronia.h"', '#include "ss_sincronia.h"\n#include "ss_prepara.h"'),
        ('        mLatestNumber.store(raw->number);',
         '''        raw->ssPublishedNs=ss_prepara::measuring.load(std::memory_order_relaxed) ? port_host_time_ns() : 0;
        mLatestNumber.store(raw->number);'''),
    ),
    'gl_renderer.cpp': (
        ('    ss_sinc::Detail ssDetail{};', '''    ss_sinc::Detail ssDetail{};
    ss_prepara::Sample ssPrep{};'''),
        ('    void ssReset(const Frame& f);', '''    ss_prepara::Sample ssPrep{};
    std::unique_ptr<ss_prepara::Index> ssStates;
    void ssReset(const Frame& f);'''),
        ('    u32 base = (u32)(rows.size() / 4);', '''    u32 base = (u32)(rows.size() / 4);
    if (ssPrep.fast && n==3 && (stride==3 || stride==4)) {
        if (stride==4) rows.insert(rows.end(),src,src+12);
        else {
            const float v[]={src[0],src[1],src[2],0,src[3],src[4],src[5],0,src[6],src[7],src[8],0};
            rows.insert(rows.end(),v,v+12);
        }
        return base;
    }'''),
        ('    std::vector<u32>& bases = stateIndex[h];', '''    if (ssPrep.fast) {
        u32 result;
        if (ssStates->add(h,data,vec4s,states,result)) {
            ++ssPrep.states;
            return result;
        }
    }
    std::vector<u32>& bases = stateIndex[h];'''),
        ('void Builder::ssReset(const Frame& f) {', '''void Builder::ssReset(const Frame& f) {
    ssPrep={};
    ssPrep.fast=ss_prepara::measuring.load(std::memory_order_relaxed) &&
        ss_sinc::enabled.load() && !gTunaCaptureFrames && !debugEnv("PETARI_GLITEMS");
    if (ssPrep.fast) {
        if (!ssStates) ssStates=std::make_unique<ss_prepara::Index>();
        ssStates->next();
    }'''),
        ('        if (op != CMD_DRAW) {', '''        // No saltar escrituras TEV. Un mismo índice puede designar dos bancos.
        // Tampoco se saltan copias, marcadores, órdenes XF ni enlaces EFB.
        if (ssPrep.fast && op==CMD_BP) {
            const u32 reg=c[0]>>24;
            if (!isTevColorReg(reg) && bp[reg]==(c[0]&0xffffffu)) {
                ++ssPrep.bp;
                ++c;
                continue;
            }
        }
        if (ssPrep.fast && op==CMD_TEX && boundTex[c[0]&7]==c[1]) {
            ++ssPrep.tex;
            c+=2;
            continue;
        }
        if (op != CMD_DRAW) {'''),
        ('''            for (u32 i = 0; i < count; i++) {
                u32 a = addr + i;
                if (a < 0x1000) {''', '''            // Copia bit a bit en un solo banco. Mantener las invalidaciones y
            // el camino original si el tramo cruza el límite de registros.
            if (ssPrep.fast && addr<0x1000 && count<=0x1000-addr) {
                std::memcpy(xfMem+addr,c,size_t(count)*4);
                ssPrep.xf+=count;
            } else if (ssPrep.fast && addr>=0x1000 && addr<0x1100 && count<=0x1100-addr) {
                std::memcpy(xfRegs+(addr-0x1000),c,size_t(count)*4);
                ssPrep.xf+=count;
            } else for (u32 i = 0; i < count; i++) {
                u32 a = addr + i;
                if (a < 0x1000) {'''),
        ('    ssReplay(f,use ? part->f.cmds.size() : 0,ordinal,false);',
         '''    ssReplay(f,use ? part->f.cmds.size() : 0,ordinal,false);
    out.ssPrep=ssPrep;'''),
        ('        if (part) part->release();',
         '''        if (part) part->release();
        if (ss_flujo::trial.mode==10) out->ssPrep.built=port_host_time_ns();'''),
        ('        if (ss_cs::trial.mode || ss_flujo::trial.syncTrial()) ssTime=port_host_time_ns();',
         '''        if (ss_cs::trial.mode || ss_flujo::trial.syncTrial() || ss_flujo::trial.mode==10)
            ssTime=port_host_time_ns();'''),
        ('        if (ss_flujo::trial.syncTrial() && im.uploadOnWorker) {',
         '''        if (ss_flujo::trial.mode==10)
            port_log("[ss-prepara-inicio] rev=8 worker=%u",unsigned(im.uploadOnWorker));
        if ((ss_flujo::trial.syncTrial() || ss_flujo::trial.mode==10) && im.uploadOnWorker) {'''),
        ('            ss_flujo::trial.take(done->ssTimes,port_host_time_ns());',
         '''            const int64_t ssNow=port_host_time_ns();
            if (ss_flujo::trial.mode==10)
                ss_prepara::window.take(done->ssPrep,done->ssTimes,done->ssDetail,
                    done->frame ? done->frame->ssPublishedNs : 0,ssNow);
            ss_flujo::trial.take(done->ssTimes,ssNow);'''),
    ),
    'host.cpp': (
        ('            ss_flujo::trial.report(recorded);',
         '''            if (ss_flujo::trial.mode==10)
                ss_prepara::window.report(ss_flujo::trial.step,ss_flujo::trial.route(),ssPresentMs,ssSwapMs);
            ss_flujo::trial.report(recorded);'''),
    )
}

def patch(files,reverse=False):
    out=files.copy()
    for name,changes in EDITS.items():
        s=out[name]
        for old,new in (reversed(changes) if reverse else changes):
            a,b=(new,old) if reverse else (old,new)
            if s.count(a)!=1 or (not reverse and b in s):
                raise ValueError(f'Paso 8 parcial o cambio local en {name} junto a {old.strip()[:55]}')
            s=s.replace(a,b)
        out[name]=s
    return out
