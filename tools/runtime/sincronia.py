"""Paso 5. El preparador sigue siendo el único propietario de Builder."""
RECORDER=(
    ('#include "ss_mesh.h"', '#include "ss_mesh.h"\n#include "ss_sincronia.h"'),
    ('    void replayDraws(DlEntry& e) {', '''    ss_sinc::Recorder ssAdvance;
    void replayDraws(DlEntry& e) {
        ssAdvance.checkpoint(*frame,frameNumber);'''),
    ('        frame->draws++;', '''        frame->draws++;
        ssAdvance.checkpoint(*frame,frameNumber);'''),
    ('        frame = frameQueue().publish(std::move(frame));', '''        ssAdvance.next(*frame);
        frame = frameQueue().publish(std::move(frame));'''),
)
BUILDER=(
    ('    ss_cs::Times ssTimes;', '''    ss_cs::Times ssTimes;
    ss_sinc::Detail ssDetail{};'''),
    ('    void build(std::shared_ptr<const Frame> frame, Prepared& out);', '''    void build(std::shared_ptr<const Frame> frame, Prepared& out, ss_sinc::Part* part=nullptr);
    void ssReset(const Frame& f);
    bool ssReplay(const Frame& f,size_t from,u32& ordinal,bool early);
    void ssStart(ss_sinc::Part& part);'''),
    ('''void Builder::build(std::shared_ptr<const Frame> frame, Prepared& out) {
    const Frame& f = *frame;''','''void Builder::ssReset(const Frame& f) {'''),
    ('''    u32 ordinal = 0;

    const u32* c = f.cmds.data();
    const u32* end = c + f.cmds.size();''','''}

// Solo se llama en límites de comandos completos. No se vacían los lotes
// entre ambas partes. Los offsets, registros y el ordinal siguen en Builder.
bool Builder::ssReplay(const Frame& f,size_t from,u32& ordinal,bool early) {
    if (from>=f.cmds.size()) return from==f.cmds.size();
    const u32* c = f.cmds.data()+from;
    const u32* end = f.cmds.data()+f.cmds.size();'''),
    ('''        u32 op = *c++;
        if (op != CMD_DRAW) {''','''        u32 op = *c++;
        if (early) {
            constexpr unsigned lengths[]={0,2,1,4,2,5,10,1,kCameraWords};
            const auto left=size_t(end-c);
            if (!op || op>CMD_CAMERA || left<lengths[op] ||
                (op==CMD_XF && c[1]>left-2)) return false;
        }
        if (op != CMD_DRAW) {'''),
    ('            if ((it.copy[9] >> 14) & 1) {', '''            if ((it.copy[9] >> 14) & 1) {
                if (early) return false;'''),
    ('                if (c == end || *c >= f.ssIndices.size()) { c = end; break; }',
     '''                if (c == end || *c >= f.ssIndices.size()) {
                    if (early) return false;
                    c = end; break;
                }'''),
    ('                    uid.screenTexGens = screenTexGens(f, it, first, uid);',
     '''                    if (early) return false;  // se necesitan los vértices originales
                    uid.screenTexGens = screenTexGens(f, it, first, uid);'''),
    ('            port_log("gl: bad recording opcode %u", op);',
     '''            if (early) return false;
            port_log("gl: bad recording opcode %u", op);'''),
    ('    // Storage buffers must not be empty.', '''    return true;
}

void Builder::ssStart(ss_sinc::Part& part) {
    part.timing.begin=port_host_time_ns();
    part.ready=false;
    if (!gTunaCaptureFrames && !debugEnv("PETARI_GLITEMS")) {
        ssReset(part.f);
        dbgFrame=nullptr;
        part.ordinal=0;
        part.ready=ssReplay(part.f,0,part.ordinal,true);
    }
    part.timing.end=port_host_time_ns();
}

void Builder::build(std::shared_ptr<const Frame> frame,Prepared& out,ss_sinc::Part* part) {
    const Frame& f=*frame;
    const bool use=part && !gTunaCaptureFrames && !ssNarrow &&
        ss_sinc::enabled.load() && part->matches(f);
    out.ssDetail=part ? part->timing : ss_sinc::Detail{};
    out.ssDetail.used=use;
    if (!use) ssReset(f);
    dbgFrame=&f;
    u32 ordinal=use ? part->ordinal : 0;
    ssReplay(f,use ? part->f.cmds.size() : 0,ordinal,false);

    // Storage buffers must not be empty.'''),
)
WORKER=(
    ('    std::condition_variable workCv;', '''    std::condition_variable workCv;
    ss_sinc::Slot ssSlot;
    void ssOffer(const Frame& f,uint64_t number);'''),
    ('void Renderer::Impl::workerMain() {','''void Renderer::Impl::ssOffer(const Frame& f,uint64_t number) {
    if (!ss_sinc::enabled.load()) return;
    std::unique_ptr<ss_sinc::Part> part;
    {
        std::unique_lock<std::mutex> lock(workLock,std::try_to_lock);
        if (!lock) return;
        part=ssSlot.claim(!wanted && !stash,lastRequested,number);
    }
    if (!part) return;
    const bool ok=part->snapshot(f,number);
    std::lock_guard<std::mutex> lock(workLock);
    if (ssSlot.enqueue(std::move(part),ok && !wanted && !stash,lastRequested))
        workCv.notify_one();
}

void Renderer::Impl::workerMain() {
    std::unique_ptr<ss_sinc::Part> part;'''),
    ('            workCv.wait(lock, [&] { return wanted != nullptr; });', '''            ssSlot.idle=true;
            workCv.wait(lock, [&] { return wanted || ssSlot.queued; });
            ssSlot.idle=false;
            if (!wanted) {
                part=std::move(ssSlot.queued);
                lock.unlock();
                workerBuilder.ssStart(*part);
                continue;
            }
            ssSlot.cancel();'''),
    ('        workerBuilder.build(std::move(frame), *out);','''        workerBuilder.build(std::move(frame), *out,part.get());
        if (part) part->release();'''),
    ('        if (out->ssTimes.begin) out->ssTimes.ready=port_host_time_ns();',
     '''        if (part) ssSlot.free=std::move(part);
        if (out->ssTimes.begin) out->ssTimes.ready=port_host_time_ns();'''),
    ('        if (ss_cs::trial.mode) ssTime=port_host_time_ns();',
     '''        if (ss_cs::trial.mode || ss_flujo::trial.syncTrial()) ssTime=port_host_time_ns();'''),
    ('        im.worker = std::thread([&im] {', '''        if (ss_flujo::trial.syncTrial() && im.uploadOnWorker) {
            im.ssSlot.free=std::make_unique<ss_sinc::Part>();
            ss_sinc::submit.store(+[](const Frame& f,uint64_t n) {
                if (sImpl) sImpl->ssOffer(f,n);
            },std::memory_order_release);
        }
        im.worker = std::thread([&im] {'''),
    ('            ss_flujo::trial.take(done->ssTimes,port_host_time_ns());',
     '''            if (ss_flujo::trial.syncTrial()) {
                const auto& t=done->ssTimes;
                ss_sinc::stats.take(done->ssDetail,t.request,t.begin,t.ready,ss_flujo::trial.end);
            }
            ss_flujo::trial.take(done->ssTimes,port_host_time_ns());'''),
)
PROBE=(
    ('''        glBindFramebuffer(GL_FRAMEBUFFER, dst.fbo);
        if (ssTrace) ssTrace->bound=port_host_time_ns();''',
     '''        ss_sinc::Probe ssProbe(ss_flujo::trial.syncTrial() && ssTrace && !ssGrouped &&
            !vr && !zcopy && dw==152 && dh==85 && (it.copyPixFmt&7)==1 &&
            src.width==640 && src.height==528 && ss_flujo::target(it,dw,dh));
        glBindFramebuffer(GL_FRAMEBUFFER, dst.fbo);
        ssProbe.mark(0);
        if (ssTrace) ssTrace->bound=port_host_time_ns();'''),
    ('        if (ssTrace && ssTrace->postFx) {', '''        ssProbe.mark(1);
        if (ssTrace && ssTrace->postFx) {'''),
    ('        glUniform4f(copyRectLoc, sx0 / (float)src.width, sy0 / (float)src.height, sx1 / (float)src.width, sy1 / (float)src.height);',
     '''        ssProbe.mark(2);
        glUniform4f(copyRectLoc, sx0 / (float)src.width, sy0 / (float)src.height, sx1 / (float)src.width, sy1 / (float)src.height);'''),
    ('''        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, compact && zcopy ? src.depth : src.color);''',
     '''        ssProbe.mark(3);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, compact && zcopy ? src.depth : src.color);'''),
    ('''        if (ssTrace) ssTrace->ready=port_host_time_ns();
        glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);''',
     '''        if (ssTrace) ssTrace->ready=port_host_time_ns();
        ssProbe.mark(4);
        glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        ssProbe.mark(5);'''),
)
EDITS={'gx_recorder.cpp':RECORDER,'gl_renderer.cpp':BUILDER+WORKER+PROBE}


def patch(files):
    result=files.copy()
    for name,changes in EDITS.items():
        src=files[name]
        if changes[0][1] in src:
            if not all(src.count(new)==1 for _,new in changes):
                raise ValueError(f'Instalación incompleta de sincronía en {name}.')
            continue
        for old,new in changes:
            if src.count(old)!=1 or new in src:
                raise ValueError(f'Paso 5 no reconoce {name} en {old.strip()[:72]}')
            src=src.replace(old,new)
        result[name]=src
    return result
