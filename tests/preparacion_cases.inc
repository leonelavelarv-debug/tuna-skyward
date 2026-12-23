// Comandos sintéticos para el constructor, sin archivos de juego.
static void preparaCases() {
    auto& trial=ss_flujo::trial;
    trial={};
    trial.mode=10;
    ss_sinc::enabled=false;
    ss_prepara::measuring=true;
    for (unsigned route:{0,11,11,0,0,11,11,0}) {
        assert(trial.route()==route && !trial.usesEfb() && !trial.usesXfb());
        assert(ss_sinc::enabled.load()==(route==11));
        assert(!ss_flujo::gate.open && !ss_flujo::narrow.load());
        trial.w.eligible=3;
        trial.report();
    }
    // Ocho claves iguales con datos distintos. La novena vuelve al índice original.
    ss_prepara::Index table{};
    std::vector<float> data;
    uint32_t base=0;
    table.next();
    for (int i=0;i<9;i++) {
        float v[]={float(i),2.f,3.f,4.f};
        assert(table.add(42,v,1,data,base)==(i<8));
        if (i<8) assert(base==unsigned(i));
    }
    float v[]={2.f,2.f,3.f,4.f};
    assert(table.add(42,v,1,data,base) && base==2 && data.size()==32);
    table.stamp=UINT16_MAX;
    table.next();
    data.clear();
    assert(table.add(42,v,1,data,base) && base==0 && data.size()==4);
    ss_prepara::Window w{};
    ss_prepara::Sample sample{};
    sample.fast=true;
    sample.built=170;
    ss_cs::Times t{115,130,190,200,0,0,0};
    ss_sinc::Detail prefix{5,65,110,400,true};
    w.take(sample,t,prefix,100,210);
    assert(w.used==1 && w.early==35 && w.copy==5 && w.age==110 && w.queue==15);
    assert(w.upload==20 && w.build==40 && w.deliver==10 && w.toRequest==15);
    w.take(sample,t,prefix,120,210);
    assert(w.invalid==1 && w.used==1);
    w.take(sample,t,prefix,100,195);
    assert(w.invalid==2);
    Builder worker{},original{};
    Prepared control{},fast{};
    ss_sinc::Part part;
    uint32_t seed=74123;
    for (unsigned frame=1;frame<=64;++frame) {
        auto f=std::make_shared<Frame>();
        f->number=frame;
        auto add=[&](std::initializer_list<uint32_t> cmd) {
            f->cmds.insert(f->cmds.end(),cmd);
        };
        uint32_t first=0;
        for (unsigned j=0;j<112;++j) {
            seed=seed*1664525u+1013904223u;
            if ((j&7)==0) {
                add({CMD_XF,0xffe,4,1,2,3,4});
                add({CMD_XF,0x10ff,2,0,0});
                add({CMD_XF,0x400,9,0,1,2,3,4,5,6,7,8});
                add({CMD_XF,0x1018,1,j});
                add({CMD_BP,0xe0800001,CMD_BP,0xe0000001,CMD_BP,0xe0000001});
                add({CMD_TEX_EFB,0,99,32,32,0x4400});
                add({CMD_MARKER,(j&8)?MARK_HUD_END:MARK_HUD_BEGIN});
            }
            if (j%3==0) add({CMD_XF,j%96,4,0x3f800000,seed&255,0,1});
            const auto bp=0x41000000u | ((j/5)&31);
            add({CMD_BP,bp,CMD_TEX,0,j/8,CMD_DRAW,0x90,0,first,3});
            first+=9;
            add({CMD_BP,bp,CMD_TEX,0,j/8,CMD_DRAW,0x98,0,first,4});
            first+=12;
            if (j==43) {
                ss_sinc::enabled=true;
                assert(part.snapshot(*f,frame));
                worker.ssStart(part);
                assert(part.ready);
            }
        }
        add({CMD_EFB_COPY,3,0,639|(455<<10),0,0,0,0,0,0,1<<14});
        f->verts.resize(first,0);
        f->xfbCopies=1;
        ss_sinc::enabled=false;
        original.build(f,control);
        // Cambio de ruta justo después de preparar el prefijo.
        ss_sinc::enabled=frame%4!=0;
        worker.build(f,fast,(frame&1)?&part:nullptr);
        assert(fast.ssPrep.fast==(frame%4!=0));
        assert(fast.ssDetail.used==bool(frame&1));
        if (fast.ssPrep.fast) {
            assert(fast.ssPrep.bp && fast.ssPrep.tex && fast.ssPrep.xf && fast.ssPrep.states);
        }
        equivalent(control,fast);
        part.release();
    }
    ss_sinc::enabled=false;
    ss_prepara::measuring=false;
    trial={};
    puts("OK preparación GX, colisiones, prefijos, cambios de ruta y 64 cuadros idénticos");
}
