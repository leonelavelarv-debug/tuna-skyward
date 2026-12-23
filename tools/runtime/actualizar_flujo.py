#!/usr/bin/env python3
"""Actualiza SOUP01 hasta el paso 9 sin regenerar el runtime."""
import hashlib
import os
import sys
import tempfile
from pathlib import Path
if __package__:
    from . import sincronia, efb_directo, salida, preparacion, datos
else:
    import sincronia, efb_directo, salida, preparacion, datos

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

# Anclas de la versión 4.0. Tomar los deltas antes de que se reinicien los
# contadores de bloques de 120. El muestreo no fuerza sincronización de GL.
EFB_EDITS=(
    ('    const auto ssBefore=ssFlow.w.targets;', '''    const auto ssBefore=ssFlow.w.targets;
    const auto ssTileHitsBefore=ssMenu.extra.hits;
    const auto ssColorsBefore=ss_render::profile.calls[ss_render::Color];
    const auto ssColorNsBefore=ss_render::profile.ns[ss_render::Color];'''),
    ('        ssFlow.w.narrowFrames+=!this->cur->ssCompact.empty();',
     '''        ssFlow.w.narrowFrames+=!this->cur->ssCompact.empty();
        ssFlow.w.rowFrames+=ss_menu::rowStats.groups>ssFirstGroup;
        ssFlow.w.tileHits+=ssMenu.extra.hits-ssTileHitsBefore;
        ssFlow.w.colorCalls+=ss_render::profile.calls[ss_render::Color]-ssColorsBefore;
        ssFlow.w.colorNs+=ss_render::profile.ns[ss_render::Color]-ssColorNsBefore;'''),
)
PREVIOUS={
    'ss_menu.h':'031300986cd02501218377681337921322dff00d1ac59a4cd3a7de68784b6648',
    'ss_flujo.h':'0c6c197da90a4187e6f6d16d2505a0b839de7ff94d8ce4e2ed4bc5713a28273f',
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
            original=src
            if name=='gl_renderer.cpp':
                for anchor,extra in EFB_EDITS:
                    original=original.replace(extra,anchor)
            if not all(original.count(new)==1 for _,new in edits):
                raise ValueError(f"Integración parcial de flujo en {name}")
        else:
            for old,new in edits:
                if src.count(old)!=1:
                    raise ValueError(f"No se reconoció {name} en {old.strip()[:72]}")
                src=src.replace(old,new)
        if name=='gl_renderer.cpp':
            for old,new in EFB_EDITS:
                if src.count(old)!=1:
                    raise ValueError('No se reconocieron los contadores EFB del paso 4.')
                if new not in src:
                    src=src.replace(old,new)
        out[name]=src
    return out

def update(workspace,paso5=False,paso6=False,paso7=False,paso8=False,paso9=False):
    ws=Path(workspace).resolve(strict=True)
    root=ws/'runtime-skyward-soup01'
    dst=root/'tuna_gx'/'src'
    if not (dst/'ss_cs.h').is_file() or dst.resolve()!=dst or any((dst/n).is_symlink() for n in [*EDITS,*PREVIOUS,*sincronia.EDITS,'gx_record.h','ss_prepara.h','ss_datos.h','ss_sincronia.h','ss_efb_directo.h']):
        raise ValueError('Se requiere la copia local del paso 3 en runtime-skyward-soup01/tuna_gx/src.')
    before={name:(dst/name).read_bytes() for name in EDITS}
    installed7=b'[ss-salida-inicio]' in before['host.cpp'] or b'ssFlow.usesEfb(' in before['gl_renderer.cpp']
    installed8=any(b'ss_prepara::' in s for s in before.values())
    installed9=any(b'ss_datos::' in s for s in before.values())
    paso9=paso9 or installed9
    paso8=paso8 or installed8 or paso9
    paso7=paso7 or installed7 or paso8
    if paso8:
        before['gx_record.h']=(dst/'gx_record.h').read_bytes()
    if paso7:
        xfb=dst/'ss_xfb.h'
        if (xfb.is_symlink() or not xfb.is_file() or
            xfb.read_bytes().replace(b'\r\n',b'\n')!=Path(__file__).with_name('ss_xfb.h').read_bytes().replace(b'\r\n',b'\n')):
            raise ValueError('Cabecera XFB local ausente o modificada. Se conserva la copia privada.')
    paso6=paso6 or paso7 or b'ss_directo::Pipeline' in before['gl_renderer.cpp']
    paso5=paso5 or paso6 or b'ss_sinc::Slot' in before['gl_renderer.cpp']
    if paso5:
        before['gx_recorder.cpp']=(dst/'gx_recorder.cpp').read_bytes()
    original={n:src.decode().replace('\r\n','\n') for n,src in before.items()}
    if installed9:
        original=datos.patch(original,reverse=True)
    if installed8:
        original=preparacion.patch(original,reverse=True)
    if installed7:
        original=salida.patch(original,reverse=True)
    if 'ss_directo::Pipeline' in original['gl_renderer.cpp']:
        original=efb_directo.patch(original,reverse=True)
    # Retirar en memoria únicamente las sustituciones conocidas para
    # verificar también las anclas de 4.1 antes de una segunda instalación.
    if paso5 and 'ss_sinc::Slot' in original['gl_renderer.cpp']:
        sincronia.patch(original)
        for name,changes in sincronia.EDITS.items():
            for old,new in reversed(changes):
                if original[name].count(new)!=1:
                    raise ValueError(f'Paso 5 parcial en {name}')
                original[name]=original[name].replace(new,old)
    changed=patch(original)
    if paso5:
        changed=sincronia.patch(changed)
    if paso6:
        changed=efb_directo.patch(changed)
    if paso7:
        changed=salida.patch(changed)
    if paso8:
        changed=preparacion.patch(changed)
    if paso9:
        changed=datos.patch(changed)
    result={n:(s.replace('\n','\r\n') if b'\r\n' in before[n] else s).encode() for n,s in changed.items()}
    headers={**PREVIOUS,'ss_sincronia.h':None,'ss_prepara.h':None,'ss_datos.h':None}
    if paso6:
        headers['ss_efb_directo.h']='678eb87b1ae76c5c443d48b4a640abbe28b5f96965be58d7ebbb7a9c5c316938'
    for name,expected in headers.items():
        header=Path(__file__).with_name(name).read_bytes().replace(b'\r\n',b'\n')
        if not (dst/name).exists() and name in ('ss_flujo.h','ss_sincronia.h','ss_efb_directo.h','ss_prepara.h','ss_datos.h'):
            result[name]=header
            continue
        before[name]=(dst/name).read_bytes()
        old=before[name].replace(b'\r\n',b'\n')
        if old==header:
            result[name]=before[name]
        elif (hashlib.sha256(old).hexdigest()==expected or
              (name=='ss_flujo.h' and hashlib.sha256(old).hexdigest() in (
                  'ea6ca967089e9dde84cc67be1a05f78d9b1863db88fea12e44979132f0a4195d',
                  '202a66e4d7469a5355661ef8a5c20f123052d558f3fbc89b22100e432722edd5',
                  '8b0b040e02b46ea74566c8010acf14702bf181d9d7f1c4a2022d8b9a653c932c',
                  '981708ac24a3e0c9fb88da57ad342b2c0d00400cff0509d7d138d7b1c3f6b5d9',
                  '52661767f53621eb0e14dbc23c4361165954e77b2459944c107ab4652ffca703'))):
            result[name]=header.replace(b'\n',b'\r\n') if b'\r\n' in before[name] else header
        else:
            raise ValueError(f'La cabecera local {name} ha cambiado. Se conserva sin cambios.')
    todo=[n for n in result if before.get(n)!=result[n]]
    if not todo:
        print('Integración ya aplicada. No se toca el runtime.')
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
        update(sys.argv[1],'--sincronia' in sys.argv[2:],'--directo' in sys.argv[2:],'--salida' in sys.argv[2:],'--preparacion' in sys.argv[2:],'--datos' in sys.argv[2:])
    except (ValueError,OSError) as exc:
        sys.exit(f'Actualización cancelada. {exc}')
