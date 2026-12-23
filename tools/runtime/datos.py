"""Paso 9. Datos de GPU divididos por consumidor e identificadores sin pérdida."""
EDITS={
    'gl_renderer.cpp': (
        ('    ss_sinc::Detail ssDetail{};', '''    ss_sinc::Detail ssDetail{};
    ss_datos::Buffers ssData;
    ss_datos::Sample ssBytes{};'''),
        ('    std::unique_ptr<ss_prepara::Index> ssStates;', '''    std::unique_ptr<ss_prepara::Index> ssStates;
    ss_datos::Buffers ssData;
    decltype(stateIndex) ssPixelIndex;'''),
        ('        int dtexH[4] = {};', '''        bool ssU16 = false;
        int dtexH[4] = {};'''),
        ('    u32 addState(const float* data, size_t vec4s);',
         '    u32 addState(const float* data, size_t vec4s, bool pixel=false);'),
        ('u32 Builder::addState(const float* data, size_t vec4s) {',
         '''u32 Builder::addState(const float* data, size_t vec4s, bool pixel) {
    // En Mali, la etapa de vértices consulta luz y proyección en una textura.
    // El fragment shader recibe v_pix y usa exclusivamente el SSBO de píxel.
    const bool fs=pixel && ssData.split;
    auto& pool=fs ? ssData.pixel : states;'''),
        ('    std::vector<u32>& bases = stateIndex[h];',
         '    std::vector<u32>& bases = (fs ? ssPixelIndex : stateIndex)[h];'),
        ('        if (memcmp(&states[(size_t)b * 4], data, vec4s * 16) == 0) return b;',
         '''        if (size_t(b)*4+vec4s*4<=pool.size() &&
            memcmp(&pool[size_t(b)*4],data,vec4s*16)==0) return b;'''),
        ('''    u32 base = (u32)(states.size() / 4);
    states.insert(states.end(), data, data + vec4s * 4);''',
         '''    u32 base = (u32)(pool.size() / 4);
    pool.insert(pool.end(), data, data + vec4s * 4);'''),
        ('pixBase = addState(&px.tevReg[0][0], sizeof(px) / 16);',
         'pixBase = addState(&px.tevReg[0][0], sizeof(px) / 16, true);'),
        ('    ssPrep={};', '''    ssPrep={};
    ssData.reset(ss_datos::compact.load(std::memory_order_relaxed) && gVsDataTextures &&
                 !gTunaCaptureFrames && !debugEnv("PETARI_GLITEMS"));
    if (!ssPixelIndex.empty()) ssPixelIndex.clear();'''),
        ('                vtxRec.insert(vtxRec.end(), count, lastDrawRec);',
         '                ssData.append(vtxRec,count,lastDrawRec);'),
        ('            vtxRec.insert(vtxRec.end(), count, rec);',
         '            ssData.append(vtxRec,count,rec);'),
        ('    if (vtxRec.empty()) vtxRec.push_back(0);',
         '''    ssData.finish(vtxRec);
    out.ssBytes={};
    std::swap(out.ssData,ssData);'''),
        ('    put(5, GL_SHADER_STORAGE_BUFFER, p.states.data(), p.states.size() * 4);',
         '''    const bool measureData=ss_flujo::trial.mode==11;
    auto& sample=p.ssBytes;
    const auto& pixels=p.ssData.split ? p.ssData.pixel : p.states;
    auto stateAt=measureData ? port_host_time_ns() : 0;
    put(5,GL_SHADER_STORAGE_BUFFER,pixels.data(),pixels.size()*4);
    if (measureData) sample.stateNs=port_host_time_ns()-stateAt;'''),
        ('''        putTex(2, GL_RGBA32F, GL_RGBA, GL_FLOAT, p.states.data(), p.states.size() / 4, 16);
        putTex(3, GL_R32UI, GL_RED_INTEGER, GL_UNSIGNED_INT, p.vtxRec.data(), p.vtxRec.size(), 4);''',
         '''        if (measureData) stateAt=port_host_time_ns();
        putTex(2, GL_RGBA32F, GL_RGBA, GL_FLOAT, p.states.data(), p.states.size() / 4, 16);
        const auto idAt=measureData ? port_host_time_ns() : 0;
        if (measureData) sample.stateNs+=idAt-stateAt;
        ss_datos::sendIds(fb,p.ssData,p.vtxRec,putTex,sample);
        if (measureData) {
            sample.idNs=port_host_time_ns()-idAt;
            sample.split=p.ssData.split;
            sample.vertex=p.states.size()*4;
            sample.pixel=pixels.size()*4;
            if (sample.split && sample.vertex>16 && sample.pixel>16)
                sample.savedStates=sample.vertex+sample.pixel;
            sample.other=vsample.bytes-vsample.saved+(p.rows.size()+p.recs.size())*4+
                         p.ssCount()*(p.ssSmall ? 2u : 4u);
            sample.measured=true;
        }'''),
        ('        workerBuilder.build(std::move(frame), *out,part.get());',
         '''        const auto cpuAt=ss_flujo::trial.mode==11 ? ss_cs::cpuTime() : 0;
        workerBuilder.build(std::move(frame), *out,part.get());'''),
        ('        if (ss_flujo::trial.mode==10) out->ssPrep.built=port_host_time_ns();',
         '        if (ss_flujo::trial.times()) out->ssPrep.built=port_host_time_ns();'),
        ('        out->ssTimes.end=ssBuiltAt;', '''        out->ssTimes.end=ssBuiltAt;
        if (cpuAt) out->ssBytes.cpuNs=ss_cs::cpuTime()-cpuAt;'''),
        ('ss_cs::trial.mode || ss_flujo::trial.syncTrial() || ss_flujo::trial.mode==10)',
         'ss_cs::trial.mode || ss_flujo::trial.syncTrial() || ss_flujo::trial.times())'),
        ('        if (ss_flujo::trial.mode==10)\n            port_log("[ss-prepara-inicio]',
         '''        if (ss_flujo::trial.mode==11)
            port_log("[ss-datos-inicio] rev=9 worker=%u texturas=%u",
                     unsigned(im.uploadOnWorker),unsigned(gVsDataTextures));
        if (ss_flujo::trial.times())
            port_log("[ss-prepara-inicio]'''),
        ('            if (ss_flujo::trial.mode==10)\n                ss_prepara::window.take',
         '''            if (ss_flujo::trial.mode==11) ss_datos::window.take(done->ssBytes);
            if (ss_flujo::trial.times())
                ss_prepara::window.take'''),
    ),
    'host.cpp': (
        ('            if (ss_flujo::trial.mode==10)\n                ss_prepara::window.report',
         '''            if (ss_flujo::trial.mode==11)
                ss_datos::window.report(ss_flujo::trial.step,ss_flujo::trial.route());
            if (ss_flujo::trial.times())
                ss_prepara::window.report'''),
    )
}

def patch(files,reverse=False):
    out=files.copy()
    for name,changes in EDITS.items():
        s=out[name]
        for old,new in (reversed(changes) if reverse else changes):
            a,b=(new,old) if reverse else (old,new)
            if s.count(a)!=1 or (not reverse and b in s):
                raise ValueError(f'Paso 9 parcial o cambio local en {name} junto a {old.strip()[:55]}')
            s=s.replace(a,b)
        out[name]=s
    return out
