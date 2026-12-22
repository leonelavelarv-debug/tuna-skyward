#!/usr/bin/env python3
"""Paso 4 sobre la copia de GX de SOUP01 ya preparada. No regenera el runtime."""
import os
import sys
import tempfile
from pathlib import Path

INC='#include "ss_cs.h"'
ADD=INC+'\n#include "ss_flujo.h"'
EDITS={
'gl_renderer.cpp': (
    ('    std::vector<u32> indices;', '''    std::vector<u32> indices;
    std::vector<uint16_t> ssCompact;
    size_t ssCount() const { return ssCompact.empty() ? indices.size() : ssCompact.size(); }'''),
    ('    void appendIndices(u32 kind, u32 base, u32 count);', '''    std::vector<uint16_t> ssCompact;
    bool ssNarrow=false;
    size_t ssCount() const { return ssNarrow ? ssCompact.size() : indices.size(); }
    void ssAppend(u32 kind,u32 base,u32 count,const ss_mesh::Indices* mesh);'''),
    ('void Builder::appendIndices(u32 kind, u32 base, u32 count) {', '''template<class T>
static void ssEmitIndices(std::vector<T>& indices,u32 kind,u32 base,u32 count) {'''),
    ('    u32* o = indices.data() + at;', '    auto* o = indices.data() + at;'),
    ('void Builder::build(std::shared_ptr<const Frame> frame, Prepared& out) {', '''void Builder::ssAppend(u32 kind,u32 base,u32 count,const ss_mesh::Indices* mesh) {
    // Los índices son locales al lote. Reservar 0xffff para primitive restart.
    // Si un lote no cabe, ampliar el prefijo una vez sin alterar sus offsets.
    if (ssNarrow) {
        bool fits=base<65535 && count<=65535-base;
        if (fits && mesh && !mesh->empty())
            fits=*std::max_element(mesh->begin(),mesh->end())<65535-base;
        if (fits) {
            if (!mesh) ssEmitIndices(ssCompact,kind,base,count);
            else if (!base) ssCompact.insert(ssCompact.end(),mesh->begin(),mesh->end());
            else {
                const auto first=ssCompact.size();
                ssCompact.resize(first+mesh->size());
                for (size_t i=0;i<mesh->size();++i)
                    ssCompact[first+i]=uint16_t(base+(*mesh)[i]);
            }
            return;
        }
        indices.assign(ssCompact.begin(),ssCompact.end());
        ssCompact.clear();
        ssNarrow=false;
    }
    if (mesh) ss_mesh::append(indices,base,*mesh);
    else ssEmitIndices(indices,kind,base,count);
}

void Builder::build(std::shared_ptr<const Frame> frame, Prepared& out) {'''),
    ('    indices.clear();\n    stateIndex.clear();', '''    indices.clear();
    ssCompact.clear();
    ssNarrow=ss_flujo::narrow.load() && (ss_render::flags()&4) && !gTunaCaptureFrames;
    stateIndex.clear();'''),
    ('                if (ssIdx) ss_mesh::append(indices, ordinal - b->firstOrdinal, *ssIdx);\n                else appendIndices(kind, ordinal - b->firstOrdinal, count);',
     '                ssAppend(kind,ordinal-b->firstOrdinal,count,ssIdx);'),
    ('            if (ssIdx) ss_mesh::append(indices, firstOrdinal - b->firstOrdinal, *ssIdx);\n            else appendIndices(kind, firstOrdinal - b->firstOrdinal, count);',
     '            ssAppend(kind,firstOrdinal-b->firstOrdinal,count,ssIdx);'),
    ('    std::swap(out.indices, indices);', '''    std::swap(out.indices, indices);
    std::swap(out.ssCompact, ssCompact);'''),
    ('    p.ssSmall=(ss_render::flags()&4) && ss_render::pack(p.indices,ssShort);\n    if (p.ssSmall) put(2,GL_ELEMENT_ARRAY_BUFFER,ssShort.data(),ssShort.size()*2);',
     '''    p.ssSmall=!p.ssCompact.empty() || ((ss_render::flags()&4) && ss_render::pack(p.indices,ssShort));
    if (!p.ssCompact.empty()) put(2,GL_ELEMENT_ARRAY_BUFFER,p.ssCompact.data(),p.ssCompact.size()*2);
    else if (p.ssSmall) put(2,GL_ELEMENT_ARRAY_BUFFER,ssShort.data(),ssShort.size()*2);'''),
    ('out->uids.size(), out->indices.size());','out->uids.size(), out->ssCount());'),
    ('    const std::vector<u32>& indices = p.indices;', '    // ssCount cubre los dos anchos de índice.'),
    ('states.size() / 4, indices.size());','states.size() / 4, p.ssCount());'),
    (INC,ADD),
    ('    ss_cs::Pipeline ssCs;', '''    ss_cs::Pipeline ssCs;
    ss_flujo::Bank ssBank;
    bool ssHold=false;
    bool ssRotate=false;
    int ssTaking=-1;'''),
    ('    ss_cs::trial={};', '''    ss_flujo::trial.init();
    ss_cs::trial={};'''),
    ('    ss_cs::Times ssTimes;', '    ss_cs::Times ssTimes;\n    bool ssProtected=false;'),
    ('if (i != curFb && i != busyBuilt) {','if (i != curFb && i != busyBuilt && i != ssTaking) {'),
    ('            out->ssTimes.early=ssEarly;', '''            out->ssTimes.early=ssEarly;
            out->ssProtected=ssHold;
            ssHold=false;'''),
    ('if (mustBuilt && ss_cs::refill()) requestLatest(true);',
     'if (out->ssProtected || (mustBuilt && ss_cs::refill())) requestLatest(true);'),
    ('if (ss_cs::trial.mode) out->ssTimes.begin=t0;',
     'if (ss_cs::trial.mode || ss_flujo::trial.mode) out->ssTimes.begin=t0;'),
    ('if (built && (built->mustRender ||', 'if (built && (built->ssProtected || built->mustRender ||'),
    ('if (wanted && (wantedMust || onlyEmpty)) return false;',
     'if (wanted && (ssHold || wantedMust || onlyEmpty)) return false;'),
    ('    ssWantedAt=ssTime;', '''    ssHold=ss_flujo::trial.mode && ss_flujo::gate.reserve(next->number,
        !must && !wanted && !built && !onlyEmpty);
    ssWantedAt=ssTime;'''),
    ('    return published > rendered ? (int)(published - rendered) : 0;',
     '''    if (ss_flujo::trial.mode) return ss_flujo::gate.lag(published,rendered);
    return published > rendered ? (int)(published - rendered) : 0;'''),
    ('        done = std::move(im.built);', '''        done = std::move(im.built);
        if (done && ss_flujo::trial.mode) {
            im.ssTaking=done->fbIndex;
            ss_flujo::trial.take(done->ssTimes,port_host_time_ns());
        }'''),
    ('        im.curFb = done->fbIndex;', '        im.curFb = done->fbIndex;\n        im.ssTaking=-1;'),
    ('    const int64_t ssCpuStart=ssTrial.mode ? ss_cs::cpuTime() : 0;',
     '''    auto& ssFlow=ss_flujo::trial;
    const auto ssBefore=ssFlow.w.targets;
    const int64_t ssCpuStart=(ssTrial.mode || ssFlow.mode) ? ss_cs::cpuTime() : 0;'''),
    ('        ss_render::profile.saved+=uint64_t(dw)*dh*(4-ss_render::bpp(dst.format));',
     '''        if (ssRotate && format==GL_RGBA8) {
            if (ssBank.rotate(dst)) ++ss_flujo::trial.w.swapped;
            else ++ss_flujo::trial.w.errors;
        }
        ss_render::profile.saved+=uint64_t(dw)*dh*(4-ss_render::bpp(dst.format));'''),
    ('                doCopy(it,*cur,r,eye!=nullptr,group,direct,phase==ss_render::Color ? &trace : nullptr,false,noInvalidate,ssInRow);',
     '''                const bool selected=ssFlow.mode && ssFlat && cur==&efb && !ssInRow &&
                    !direct && !gTunaDebugView && phase==ss_render::Color &&
                    cur->width==640 && cur->height==528 &&
                    ss_flujo::target(it,1+(it.copy[2]&1023),1+((it.copy[2]>>10)&1023)) &&
                    !isKeptEfbCopy((it.copy[3]&ss_copies::mask)<<5);
                ss_flujo::Sample watch;
                if (selected) {
                    watch.begin(ssFlow.w,ssFlow.w.targets==ssBefore);
                    ssRotate=ssFlow.route()==2;
                }
                doCopy(it,*cur,r,eye!=nullptr,group,direct,phase==ss_render::Color ? &trace : nullptr,false,noInvalidate,ssInRow);
                if (selected) {
                    ssRotate=false;
                    watch.finish(ssFlow.w);
                }'''),
    ('    if (ssTrial.mode) ssTrial.finish(', '''    if (ssFlow.mode) {
        ssFlow.w.narrowFrames+=!this->cur->ssCompact.empty();
        ssFlow.finish(ssStart,ssElapsed,ssCpuStart,ssBefore);
    }
    if (ssTrial.mode) ssTrial.finish('''),
),
'host.cpp': (
    (INC,ADD),
    ('            ssPolicy.window.waitSeconds += nowS() - a2;', '''            const double ssWaited=nowS()-a2;
            ssPolicy.window.waitSeconds += ssWaited;
            if (ss_flujo::trial.mode) ss_flujo::trial.onWait(ssWaited);'''),
    ('            ss_cs::trial.report();', '''            ss_flujo::trial.report(recorded);
            ss_cs::trial.report();'''),
)
}

COUNTS={
    "(u32)indices.size()": ("(u32)ssCount()",4),
    "this->cur->indices.size()": ("this->cur->ssCount()",7)
}

def patch(files):
    """Exige una coincidencia única por cambio, incluso en fuentes locales."""
    out=files.copy()
    for name,edits in EDITS.items():
        src=out[name]
        installed='#include "ss_flujo.h"' in src
        if name=='gl_renderer.cpp':
            for old,(new,n) in COUNTS.items():
                if src.count(new if installed else old)!=n:
                    raise ValueError('La disposición del búfer de índices difiere de la del paso 3.')
                if not installed: src=src.replace(old,new)
        if installed:
            if not all(src.count(new)==1 for _,new in edits):
                raise ValueError(f"Integración parcial de flujo en {name}")
            continue
        for old,new in edits:
            if src.count(old)!=1:
                raise ValueError(f"No se reconoció {name} en {old.strip()[:72]}")
            src=src.replace(old,new)
        out[name]=src
    return out

def update(workspace):
    ws=Path(workspace).resolve(strict=True)
    root=ws/'runtime-skyward-soup01'
    dst=root/'tuna_gx'/'src'
    if not (dst/'ss_cs.h').is_file() or dst.resolve()!=dst or any((dst/n).is_symlink() for n in [*EDITS,'ss_flujo.h']):
        raise ValueError('Se requiere la copia local del paso 3 en runtime-skyward-soup01/tuna_gx/src.')
    before={name:(dst/name).read_bytes() for name in EDITS}
    changed=patch({n:src.decode().replace('\r\n','\n') for n,src in before.items()})
    result={n:(s.replace('\n','\r\n') if b'\r\n' in before[n] else s).encode() for n,s in changed.items()}
    new='ss_flujo.h'
    result[new]=Path(__file__).with_name(new).read_bytes()
    if (dst/new).exists():
        before[new]=(dst/new).read_bytes()
        if result[new].replace(b'\r\n',b'\n')!=before[new].replace(b'\r\n',b'\n'):
            raise ValueError('La cabecera privada de flujo es distinta. Se conserva sin cambios.')
        result[new]=before[new]
    todo=[n for n in result if before.get(n)!=result[n]]
    if not todo:
        print('Paso 4 ya aplicado. No se toca el runtime.')
        return
    saved=Path(tempfile.mkdtemp(prefix='respaldo-flujo-',dir=ws))
    print('Respaldo local',saved)
    with tempfile.TemporaryDirectory(dir=ws) as tmp:
        for n in todo:
            if n in before: (saved/n).write_bytes(before[n])
            (Path(tmp)/n).write_bytes(result[n])
        written=[]
        try:
            for n in todo:
                if ((dst/n).read_bytes() if (dst/n).exists() else None)!=before.get(n):
                    raise ValueError(f'{n} ha cambiado durante la preparación.')
                os.replace(Path(tmp)/n,dst/n)
                written.append(n)
        except BaseException:
            for n in reversed(written):
                if n in before: (dst/n).write_bytes(before[n])
                else: (dst/n).unlink()
            raise
    print('Archivos actualizados',', '.join(todo))

if __name__=='__main__':
    try:
        update(sys.argv[1])
    except (ValueError,OSError) as exc:
        sys.exit(f'Paso 4 cancelado. {exc}')
