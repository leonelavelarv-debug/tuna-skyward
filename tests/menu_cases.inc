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
    // Reproyección independiente de la dirección recibida por el juego.
    auto checkPointer = [&](float x, float y) {
        constexpr float angle = 0x1200 * (2*kPi/65536.f);
        const float zx=field(kMplsZ), zy=field(kMplsZ+4), zz=field(kMplsZ+8);
        const float d=std::max(zz,std::cos(angle));
        assert(std::fabs(zx*zx+zy*zy+zz*zz-1.f)<2e-6f);
        assert(std::fabs(x-field(kPos))<2e-6f && std::fabs(y-field(kPos+4))<2e-6f);
        assert(std::fabs(std::atan2(-zx,d)/angle-x)<2e-6f);
        assert(std::fabs(std::atan2(-zy,d)/angle-y)<2e-6f);
    };
    read(0);
    for (int i=0;i<40;++i) read(16,.21f,-.14f);
    assert(n.mode==Mode::Menu && !g.yaw && !g.pitch);
    // Misma distancia ante la misma inclinación y tiempo. Sin aceleración
    // al mantener el stick ni avance extra en lecturas con el mismo reloj.
    for (int i=0;i<10;++i) read(10,1);
    checkPointer(.24f,0);
    for (int i=0;i<20;++i) read(0,1);
    checkPointer(.24f,0);
    assert(field(kSpeed)==0);
    for (int i=0;i<5;++i) read(20,1);
    checkPointer(.48f,0);
    read(20);
    read(20,-1);
    checkPointer(.432f,0);
    read(20,.63f);
    checkPointer(.456f,0);
    read(10,1,.11f);
    assert(field(kPos+4)==0);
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
    checkPointer(.016f,0);
    assert(field(kFsAcc)==0);
    read(800,1);
    checkPointer(.066f,0);
    read(15,0,0,kTunaSSRStick);
    checkPointer(0,0);
    assert(!field(kMplsRot) && !field(kMplsRot+4));

    // Recorrer filas completas del teclado desde un borde al contrario.
    for (int row=-4;row<=4;++row) {
        read(15,0,0,kTunaSSRStick);
        for (int i=0;i<5*std::abs(row);++i) read(40,0,row<0?1.f:-1.f);
        const float expectedY = row*.25f;
        for (int i=0;i<20;++i) read(40,-1);
        checkPointer(-1,expectedY);
        for (int i=1;i<=40;++i) {
            read(40,1);
            checkPointer(-1.f+i*.05f,expectedY);
        }
        read(40,1);
        checkPointer(1,expectedY);
        assert(field(kSpeed)==0);
        read(40,-1);
        checkPointer(.95f,expectedY);
        read(40,0,0,kTunaSSRStick);
        assert(!field(kMplsRot) && !field(kMplsRot+4));
    }
    // Comprobar una diagonal circular, inversión y pulsación simultánea.
    read(20,1,1);
    checkPointer(.048f/std::sqrt(2.f),-.048f/std::sqrt(2.f));
    read(20,-1,-1);
    checkPointer(0,0);
    g.invX = g.invY = -1.f;
    read(20,1,0);
    checkPointer(-.048f,0);
    g.invX = g.invY = 1.f;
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
