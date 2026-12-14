// Casos del selector de partida y el teclado. Probar las muestras KPAD,
// incluidas las llamadas repetidas y las pausas del hilo de presentación.
void MenuCases() {
    setenv("TUNA_SS_MENU_VEL","60",1);
    assert(std::fabs(SSMenuScale()-.60f)<1e-6f);
    for (const char* invalid : {"", "10", "500", "nan", "85%"}) {
        setenv("TUNA_SS_MENU_VEL",invalid,1);
        assert(SSMenuScale()==1.f);
    }
    setenv("TUNA_SS_MENU_VEL","100",1);
    g.prevRaw = g.prevHold = 0;
    n = {};
    uint32_t now = 0xffffffc0u;
    PlayerView player{};
    auto read = [&](uint32_t ms, float rx=0, float ry=0, uint32_t b=0,
                    float rt=0, float lx=0, float ly=0) {
        TunaSSRaw sample{};
        sample.ms = now += ms;
        sample.rx = rx; sample.ry = ry; sample.buttons = b; sample.rt = rt;
        sample.lx = lx; sample.ly = ly;
        V3 rot{}, acc{}, fsAcc{};
        auto hold = NaturalStep(sample,player,rot,acc,fsAcc);
        WriteSampleLocked(4,hold,rot,acc,fsAcc,sample.lx,sample.ly);
        return hold;
    };
    auto field = [](unsigned offset) {
        float value;
        std::memcpy(&value,&words[1+offset/4],4);
        return value;
    };
    read(0);
    for (int i=0;i<40;++i) read(16,.21f,-.14f);
    assert(n.mode==Mode::Menu && !g.yaw && !g.pitch);
    for (int i=0;i<10;++i) read(10,1,.11f);
    float tap = -g.yaw;
    assert(tap>.011f && tap<=.0121f && g.pitch==0);
    for (int i=0;i<20;++i) read(0,1,.11f);
    assert(g.yaw==-tap && field(kSpeed)==0);
    read(20);
    for (int i=0;i<4;++i) read(25,1);
    assert(std::fabs(g.yaw+tap+.012f)<1e-6f);
    float x = field(kPos), y = field(kPos+4);
    assert(read(33,-1,1,kTunaSSSouth)==kWA);
    assert(words[2]==kWA && field(kPos)==x && field(kPos+4)==y);
    assert(read(25,-1,1)==0);
    assert(field(kPos)==x && field(kPos+4)==y && field(kSpeed)==0);
    read(25);
    assert(read(33,1,-1,0,1)==kWA);
    assert(field(kPos)==x && field(kPos+4)==y);
    read(20,1,-1);
    assert(field(kPos)==x && field(kPos+4)==y);
    read(15,1,1,kTunaSSRStick);
    read(15,1,1);
    assert(!g.yaw && !g.pitch && !g.sw.len);
    read(20);
    for (int i=0;i<10;++i) read(10,1,0,kTunaSSRShoulder);
    assert(-g.yaw<tap*.60f && -g.yaw>.006f && field(kFsAcc)==0);
    for (int i=0;i<30;++i) read(20,1);
    float before = g.yaw;
    read(800,1);
    assert(before-g.yaw<.0211f && before-g.yaw>.0209f);
    before = g.yaw;
    read(20,-1);
    assert(g.yaw>before && g.yaw-before<.0025f);
    read(15,0,0,kTunaSSRStick);
    for (int i=0;i<60;++i) read(33,1,1);
    assert(g.yaw<-.43f && g.pitch>.43f);
    assert(field(kPos)<=1.f && field(kPos+4)>=-1.f);
    read(15,0,0,kTunaSSRStick);
    for (int i=0;i<20;++i) {
        read(33,0,0,0,0,.15f,-1);
        assert(field(kFsStick)==0 && field(kFsStick+4)==(i==0?-1.f:0.f));
    }
    read(16);
    read(16,0,0,0,0,1,.33f);
    assert(field(kFsStick)==1 && field(kFsStick+4)==0);
    read(16);
    assert(read(16,0,0,kTunaSSUp)==kWUp);
    // La mira mantiene la ganancia original y la entrada analógica libre.
    player.ptr=0x80020000;
    player.camera=2;
    read(16,1,0,0,0,.85f,.3f);
    assert(n.mode==Mode::Aim && std::fabs(g.yaw+2.2f*kDt)<1e-6f);
    assert(field(kFsStick)==.85f && field(kFsStick+4)==.3f);
}
