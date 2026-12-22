// Estos casos ejercitan el grabador y el constructor reales sin entrar al
// bucle infinito de la consola. No se utiliza memoria de ningún juego.
static void equivalent(const Prepared& a,const Prepared& b) {
    assert(a.frame==b.frame && a.number==b.number);
    assert(a.rows==b.rows && a.states==b.states && a.recs==b.recs);
    assert(a.uids==b.uids && a.vtxRec==b.vtxRec && a.indices==b.indices);
    assert(a.ssCompact==b.ssCompact && a.items.size()==b.items.size());
    assert(a.nativeW==b.nativeW && a.nativeH==b.nativeH);
    assert(a.clearAR==b.clearAR && a.clearGB==b.clearGB && a.clearZ==b.clearZ);
    for (size_t i=0;i<a.items.size();++i) {
        const auto& x=a.items[i];
        const auto& y=b.items[i];
        assert(x.type==y.type && x.marker==y.marker && sameBatchState(x,y));
        assert(x.firstWord==y.firstWord && x.endWord==y.endWord && x.firstOrdinal==y.firstOrdinal);
        assert(x.idxOffset==y.idxOffset && x.idxCount==y.idxCount && x.draws==y.draws);
        assert(x.ssRecord==y.ssRecord && x.ssMesh==y.ssMesh && x.ssWord==y.ssWord);
        assert(!memcmp(x.copy,y.copy,sizeof(x.copy)) && x.copyCmode==y.copyCmode && x.copyZmode==y.copyZmode);
    }
}

static void syncCases() {
    ss_sinc::enabled=true;
    ss_flujo::narrow=false;
    auto f=std::make_shared<Frame>();
    f->number=21;
    f->verts.resize(96,0);
    f->ssIndices.push_back(std::make_shared<ss_mesh::Indices>(ss_mesh::Indices{0,1,2,2,3,0}));
    std::vector<size_t> cuts;
    auto add=[&](std::initializer_list<uint32_t> cmd) {
        f->cmds.insert(f->cmds.end(),cmd);
        cuts.push_back(f->cmds.size());
    };
    add({CMD_BP,0x43000001});
    add({CMD_TEX,0,1});
    add({CMD_DRAW,0x90,0,0,3});
    add({CMD_DRAW,0x90,0,9,3});
    add({CMD_XF,0x1018,1,3});
    add({CMD_DRAW,ss_mesh::triangles,0,18,4,0});
    add({CMD_MARKER,MARK_HUD_BEGIN});
    add({CMD_TEX_EFB,0,2,32,32,0x600});
    add({CMD_DRAW,0x98,0,30,4});
    add({CMD_EFB_COPY,2,0,31|(31<<10),0x30,0,0,0,0,0,0x60});
    add({CMD_MARKER,MARK_HUD_END});
    add({CMD_DRAW,0x90,0,42,3});
    auto before=*f;
    f->cmds.insert(f->cmds.end(),{CMD_EFB_COPY,3,0,639|(455<<10),0,0,0,0,0,0,1<<14});
    f->xfbCopies=1;
    Prepared ref{};
    Builder normal{};
    normal.build(f,ref);
    ss_sinc::Part part;
    for (auto cut:cuts) {
        Builder worker{};
        auto subset=before;
        subset.cmds.resize(cut);
        assert(part.snapshot(subset,21));
        subset.cmds.clear();
        subset.verts.clear();
        subset.ssIndices.clear();
        assert(part.f.verts.empty() && part.f.textures.empty());
        worker.ssStart(part);
        assert(part.ready && part.matches(*f));
        Prepared result{};
        worker.build(f,result,&part);
        assert(result.ssDetail.used);
        equivalent(ref,result);
        part.release();
    }
    // Otros cuadros, mutaciones, reducción de la grabación, otra malla
    // con los mismos valores y transiciones de modo fuerzan el camino normal.
    for (int reason=0;reason<7;++reason) {
        Builder worker{};
        auto changed=before;
        if (reason==0) ++changed.number;
        if (reason==1) changed.cmds[1]^=1;
        if (reason==2) changed.startBp[5]=0x12;
        if (reason==3) changed.ssIndices[0]=std::make_shared<ss_mesh::Indices>(*f->ssIndices[0]);
        if (reason==4) changed.cmds.insert(changed.cmds.end(),12,CMD_BP);
        if (reason==5) changed.cmds.push_back(CMD_XF);
        assert(part.snapshot(changed,changed.number));
        worker.ssStart(part);
        if (reason==5) assert(!part.ready);
        if (reason==6) ss_sinc::enabled=false;
        Prepared result{};
        worker.build(f,result,&part);
        assert(!result.ssDetail.used);
        equivalent(ref,result);
        ss_sinc::enabled=true;
        part.release();
    }
    assert(!part.snapshot(*f,21));
    auto tooBig=before;
    tooBig.cmds.resize(ss_sinc::maxWords+1);
    assert(!part.snapshot(tooBig,21));
    tooBig.cmds.resize(2);
    tooBig.ssIndices.resize(ss_sinc::maxMeshes+1);
    assert(!part.snapshot(tooBig,21));
    ss_sinc::Recorder threshold;
    Frame prev{};
    prev.verts.resize(65536);
    prev.cmds.resize(16000);
    threshold.next(prev);
    assert(!threshold.at);
    prev.xfbCopies=1;
    threshold.next(prev);
    assert(threshold.at==8800);
    threshold.checkpoint(before,21);
    assert(threshold.at==8800);
    Renderer::Impl im;
    im.ssSlot.free=std::make_unique<ss_sinc::Part>();
    im.lastRequested=20;
    im.ssOffer(before,21);
    assert(!im.ssSlot.queued);
    im.ssSlot.idle=true;
    im.wanted=f;
    im.ssOffer(before,21);
    assert(!im.ssSlot.queued && im.wanted==f);
    im.wanted.reset();
    im.stash=f;
    im.ssOffer(before,21);
    assert(!im.ssSlot.queued && im.stash==f);
    im.stash.reset();
    im.ssOffer(before,22);
    assert(!im.ssSlot.queued);
    im.ssOffer(before,21);
    assert(im.ssSlot.queued && !im.ssSlot.free);
    im.ssSlot.cancel();
    assert(!im.ssSlot.queued && im.ssSlot.free);
    // El consumidor recibe solo la copia inmutable, nunca el vector vivo.
    for (int i=0;i<48;++i) {
        auto source=before;
        im.ssOffer(source,21);
        assert(im.ssSlot.queued);
        std::thread reader([&] {
            Builder worker{};
            auto block=std::move(im.ssSlot.queued);
            worker.ssStart(*block);
            Prepared result{};
            worker.build(f,result,block.get());
            assert(result.ssDetail.used);
            equivalent(ref,result);
            block->release();
            im.ssSlot.free=std::move(block);
        });
        source.cmds.resize(4096,0);
        source.ssIndices.clear();
        reader.join();
    }
    ss_sinc::Stats stats;
    stats.take({10,100,160,2048,true},140,175,200,120);
    assert(stats.before==40 && stats.pre==60 && stats.queued==35 && stats.tail==60);
    assert(stats.lateNs==20 && stats.used==1 && !stats.invalid);
    ss_sinc::enabled=false;
    puts("OK sincronía GX, 12 cortes, 7 retornos, límites, prioridad y 48 transferencias entre hilos");
}
