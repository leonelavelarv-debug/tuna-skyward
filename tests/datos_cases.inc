// Comparar por contenido lo que de verdad leen los dos shaders. Los índices de
// luz, proyección y píxel pueden cambiar al separar los espacios de direcciones.
static void dataCases() {
    ss_datos::Buffers b{};
    std::vector<uint32_t> wide;
    b.reset(true);
    b.append(wide,2,0);
    b.append(wide,3,65535);
    assert(wide.empty() && b.narrow && b.ids.back()==65535);
    b.append(wide,1,65536);
    b.append(wide,2,9);
    assert(!b.narrow && b.ids.empty() && b.split);
    assert(wide==std::vector<uint32_t>({0,0,65535,65535,65535,65536,9,9}));
    bool prior=gVsDataTextures;
    gVsDataTextures=true;
    Builder baseline{},candidate{};
    Prepared a{},c{};
    uint64_t count=0, saved=0;
    for (unsigned frame=0;frame<64;++frame) {
        auto f=std::make_shared<Frame>();
        f->number=frame+1;
        for (unsigned j=0;j<128;++j) {
            unsigned mode=(j+frame)%7;
            f->cmds.insert(f->cmds.end(),{
                CMD_XF,0x1018,1,j, CMD_XF,0x100a,1,mode*4,
                CMD_XF,0x1020,1,0x3f000000+0x100*mode,
                CMD_BP,0xe0000000|mode,CMD_BP,0xe1000000|(j%11),
                CMD_DRAW,0x90,0,18*j,3, CMD_DRAW,0x90,0,18*j+9,3});
        }
        f->verts.resize(18*128);
        ss_datos::compact=false;
        baseline.build(f,a);
        ss_datos::compact=true;
        candidate.build(f,c);
        assert(!a.ssData.split && c.ssData.split && c.ssData.narrow && c.vtxRec.empty());
        assert(c.ssData.ids.size()==a.vtxRec.size());
        assert(std::equal(a.vtxRec.begin(),a.vtxRec.end(),c.ssData.ids.begin()));
        assert(c.recs.size()==a.recs.size());
        assert(a.states.size()==c.ssData.pixel.size()+c.states.size());
        for (size_t i=0;i<c.recs.size();++i) {
            auto key=i%kRecWords;
            if (key!=kRecLights && key!=kRecProj && key!=kRecPixel) {
                assert(a.recs[i]==c.recs[i]);
                continue;
            }
            const auto& values=key==kRecPixel ? c.ssData.pixel : c.states;
            size_t bytes=key==kRecLights ? sizeof(LightState) :
                         key==kRecProj ? sizeof(ProjState) : sizeof(PixelState);
            assert(a.recs[i]*16+bytes<=a.states.size()*4 && c.recs[i]*16+bytes<=values.size()*4);
            assert(!memcmp(a.states.data()+4*a.recs[i],values.data()+4*c.recs[i],bytes));
        }
        // Tras comprobar todas las referencias, comparar también las órdenes de dibujo.
        count+=a.vtxRec.size();
        saved+=a.states.size()*4+a.vtxRec.size()*2;
        c.recs=a.recs;
        c.vtxRec=a.vtxRec;
        c.states=a.states;
        equivalent(a,c);
        if (!(frame%3)) {
            gVsDataTextures=false;
            candidate.build(f,c);
            assert(!c.ssData.split && !c.ssData.narrow);
            equivalent(a,c);
            gVsDataTextures=true;
        }
    }
    auto empty=std::make_shared<Frame>();
    candidate.build(empty,c);
    assert(c.ssData.ids.size()==1 && c.ssData.pixel.size()==4 && c.states.size()==4);
    ss_datos::compact=false;
    candidate.build(empty,c);
    assert(!c.ssData.narrow && c.ssData.ids.empty() && c.ssData.pixel.empty() && c.vtxRec.size()==1);
    gVsDataTextures=prior;
    printf("OK paso 9, 64 cuadros, %llu identificadores, %llu bytes evitados en la carga sintética\n",
           (unsigned long long)count,(unsigned long long)saved);
}
