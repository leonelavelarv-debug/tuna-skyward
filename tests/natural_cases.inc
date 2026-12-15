// Ejercitar ReadImpl y la salida KPAD completa con direcciones sintéticas big endian.
void NaturalCases(CpuContext& ctx) {
    setenv("TUNA_SS_MENU_VEL","100",1);
    setenv("TUNA_SS_ACCION_GLIFO","ab",1);
    setenv("TUNA_SS_ACCION_BOMBA","cd",1);
    setenv("TUNA_SS_ACCION_MIRA","error",1);
    assert(SSConfigured(0xab)==Mode::Lock && SSConfigured(0xcd)==Mode::Bomb);
    assert(SSConfigured(0)==Mode::Auto && SSConfigured(~0u)==Mode::Auto);
    constexpr uint32_t base = 0x80010000, slot = base-0x100, actor = 0x80020000;
    auto put = [](uint32_t addr, uint32_t value) {
        auto* ptr = Memory::GetPointer(addr,4);
        assert(ptr);
        for (int i=0; i<4; ++i) ptr[i] = value >> (24-8*i);
    };
    auto player = [&](uint32_t addr) {
        put(addr+8,0x00c80100);
        put(addr+0x60,0x80550000);
    };
    assert(!ReadPlayer(0).ptr && !ReadPlayer(0x81800000).ptr);
    put(slot,actor);
    player(actor);
    put(slot+4,actor+0x400);
    player(actor+0x400);
    assert(!ReadPlayer(base).ptr); // ambiguo
    put(slot+4,actor);
    ctx.gpr[13] = base;
    g.modo = Espada::Natural;
    g.prevHold = g.prevRaw = 0;
    raw = {};
    auto step = [](uint32_t buttons=0, float x=0, float y=0, float rt=0, float lt=0) {
        raw.buttons=buttons; raw.rx=x; raw.ry=y; raw.rt=rt; raw.lt=lt;
        raw.ms += 17;
    };
    auto read = [&] {
        assert(ReadImpl(&ctx,0,4,1,0) == 1);
        return words[1];
    };
    auto field = [](unsigned offset) {
        float v;
        std::memcpy(&v, &words[1+offset/4],4);
        return v;
    };
    step(0,1); read();
    assert(n.mode==Mode::Menu && !g.yaw && !g.sw.len);
    step(); read();
    step(0,1); read();
    assert(n.mode==Mode::Menu && g.yaw<0 && !g.sw.len);
    step();
    for (int i=0;i<30;++i) read();
    assert(n.player==actor && n.mode==Mode::Foot);
    // Selector activo con jugador válido al fondo. Al desenlazar el
    // módulo, recuperar el perfil de partida sin cambiar sus botones.
    for (auto profile : {Espada::Stick, Espada::Botones, Espada::Natural}) {
        g.modo=profile;
        filesOpen=true;
        step(); read();
        step(kTunaSSRStick); read();
        step(0,1); read();
        assert(n.mode==Mode::Menu && !g.sw.len && field(kPos)>0);
        float pointer = field(kPos);
        step(); read();
        assert(field(kPos)==pointer && !field(kSpeed) && !g.sw.len);
        step(kTunaSSSouth); assert(read()==kWA && field(kPos)==pointer);
        step(); read();
        filesOpen=false;
        step(); read();
        assert(g.modo==profile && n.mode!=Mode::Menu && !g.sw.len);
        if (profile==Espada::Stick) {
            step(0,1); read(); assert(g.charging);
            step(); read(); assert(g.sw.len);
        } else if (profile==Espada::Botones) {
            step(kTunaSSSouth,0,0,1); read(); assert(g.sw.stab);
        }
        for (int i=0;i<10;++i) { step(); read(); }
    }
    for (int i=0; i<8; ++i) {
        const float a = i*kPi/4;
        step(0,.7f*std::cos(a),.7f*std::sin(a)); read();
        assert(!g.sw.len);
        step(0,std::cos(a),std::sin(a)); read();
        assert(g.sw.frame==1 && std::fabs(g.sw.mx+std::cos(a))<.001f && std::fabs(g.sw.my-std::sin(a))<.001f);
        for (int j=0;j<9;++j) read();
        assert(!g.sw.len && !n.queued);
        step(); read();
        assert(!g.sw.len);
    }
    step(0,1); read();
    step(); read();
    step(0,-1); read();
    assert(n.queued);
    put(actor+0x348,128);
    step(0,1,0,0,1);
    assert(read()==kWB && n.mode==Mode::Wheel && !g.sw.len && !n.queued);
    const float pos = field(kPos);
    assert(pos>.95f && pos<=1);
    step(); read();
    assert(field(kPos)==pos);
    put(actor+0x348,0);
    put(actor+0x368,2);
    step(0,1); read();
    assert(n.mode==Mode::Aim && field(kPos)==0);
    step(); read();
    step(0,1); read();
    assert(field(kPos)>0);
    step(); read();
    float stable = field(kPos);
    read(); assert(field(kPos)==stable);
    step(kTunaSSRStick,0,0,1);
    assert(read()==kWA && field(kPos)==0 && !g.sw.len);
    put(actor+0x368,0);
    step(0,-1); read();
    assert(n.mode==Mode::Foot && !g.sw.len);
    step(); read();
    step(0,0,1,1); read();
    assert(g.pitch>1.5f && !g.sw.len);
    put(actor+0x348,1<<20);
    step(0,0,1); read();
    step(); read();
    assert(g.pitch>1.5f && !g.sw.len);
    step(0,1); read();
    assert(g.sw.len && !n.high);
    put(actor+0x348,1<<23);
    raw.lx = -1;
    step(kTunaSSWest);
    assert(read()==kWC && field(kFsStick)==0 && field(kPos)<-.95f);
    put(actor+0x348,0);
    put(actor+0x338,2<<16);
    step(kTunaSSSouth);
    assert(read()==0 && n.mode==Mode::Bird && g.roll>0 && field(kAcc+4)<-3);
    for(int i=0;i<6;++i) read();
    assert(std::fabs(field(kAcc+4))<=1);
    step(0,0,0,1); assert(read()==kWA);
    const float xy = field(kMplsX)*field(kMplsY) + field(kMplsX+4)*field(kMplsY+4)
                   + field(kMplsX+8)*field(kMplsY+8);
    assert(std::fabs(xy)<.0001f);
    put(actor+0x338,0);
    raw.lx = 0;
    step(); read();
    step(kTunaSSRShoulder); read();
    assert(std::fabs(field(kFsAcc))>2);
    for(int i=0;i<6;++i) read();
    assert(field(kFsAcc)==0);
    step(kTunaSSLShoulder|kTunaSSLStick);
    assert(read()==kWZ && field(kAcc+8)==field(kFsAcc+8) && std::fabs(field(kFsAcc+8))>3);
    step(kTunaSSRight|kTunaSSEast);
    assert(read()==0 && n.mode==Mode::Bomb);
    step(kTunaSSEast);
    assert(read()==0);
    step(0,0,-1,1);
    assert(read()==0 && n.pulse && !g.sw.len);
    step(kTunaSSRight|kTunaSSSouth); assert(read()==0 && n.mode==Mode::Foot);
    step(); assert(read()==0);
    step(kTunaSSStart); assert(read()==kWPlus && n.mode==Mode::Menu);
    step(kTunaSSStart|kTunaSSBack); assert(read()==0);
    step(); read();
    assert(n.mode==Mode::Foot);
    step(0,0,1,1); read();
    put(actor+0x368,2);
    assert(read()==0 && n.mode==Mode::Aim);
    assert(read()==0);
    step(); read();
    step(0,0,0,1); assert(read()==kWA);
    put(actor+0x368,0);
    put(actor+8,0x00c80101);
    step(0,1); read();
    assert(!n.player && n.mode==Mode::Menu && !g.sw.len);
    step(kTunaSSRight|kTunaSSLShoulder); assert(read()==0 && n.mode==Mode::Foot);
    step(); read();
    step(kTunaSSRStick); read();
    assert(g.sw.stab);
    PlayerView a{actor};
    for (auto c : {Mode::Cart,Mode::Bird,Mode::Boat}) { ++a.ride; assert(DetectMode(a)==c); }
    a.ride=0;
    a.flags=0x40000; assert(DetectMode(a)==Mode::Swim);
    a.flags=0x800000; assert(DetectMode(a)==Mode::Balance);
    a.flags=0x400000; assert(DetectMode(a)==Mode::Rope);
    a.flags=0; a.action=0x13; assert(DetectMode(a)==Mode::Fall);
    a.action=0x86; assert(DetectMode(a)==Mode::Dial);
    a.action=0; a.camera=0x10; assert(DetectMode(a)==Mode::Beetle);
}
