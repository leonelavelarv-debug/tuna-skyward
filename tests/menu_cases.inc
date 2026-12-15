// Casos del selector de partida y el teclado. Probar las muestras KPAD,
// incluidas las llamadas repetidas y las pausas del hilo de presentación.
void MenuCases() {
    unsetenv("TUNA_SS_MENU_VEL");
    setenv("TUNA_PUNTERO_VEL","75",1);
    assert(std::fabs(SSMenuScale()-.75f)<1e-6f);
    setenv("TUNA_SS_MENU_VEL","60",1);
    assert(std::fabs(SSMenuScale()-.60f)<1e-6f);
    unsetenv("TUNA_PUNTERO_VEL");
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
    checkPointer(.105f,0);
    for (int i=0;i<20;++i) read(0,1);
    checkPointer(.105f,0);
    assert(field(kSpeed)==0);
    for (int i=0;i<5;++i) read(20,1);
    checkPointer(.21f,0);
    read(20);
    read(20,-1);
    checkPointer(.189f,0);
    read(20,.63f);
    checkPointer(.1995f,0);
    read(10,1,.24f);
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
    checkPointer(x,y); // Un clic al inclinar el stick no centra.
    read(20);
    read(15,0,0,kTunaSSRStick);
    assert(!g.yaw && !g.pitch && !g.sw.len && !field(kSpeed));
    read(20);
    for (int i=0;i<10;++i) read(10,1,0,kTunaSSRShoulder);
    checkPointer(.016f,0);
    assert(field(kFsAcc)==0);
    read(800,1);
    checkPointer(.051f,0);
    read(15,0,0,kTunaSSRStick);
    checkPointer(0,0);
    assert(!field(kMplsRot) && !field(kMplsRot+4));

    // Recorrer filas completas del teclado desde un borde al contrario.
    for (int row=-4;row<=4;++row) {
        read(15,0,0,kTunaSSRStick);
        for (int i=0;i<7*std::abs(row);++i) read(40,0,row<0?1.f:-1.f);
        const float expectedY = row*.245f;
        for (int i=0;i<30;++i) read(40,-1,.21f);
        checkPointer(-1,expectedY);
        for (int i=1;i<=58;++i) {
            read(40,1,-.21f);
            checkPointer(std::min(1.f,-1.f+i*.035f),expectedY);
        }
        read(40,1);
        checkPointer(1,expectedY);
        assert(field(kSpeed)==0);
        read(40,-1);
        checkPointer(.965f,expectedY);
        read(40,0,0,kTunaSSRStick);
        assert(!field(kMplsRot) && !field(kMplsRot+4));
    }
    // Ganancias independientes, inversión y pulsación simultánea.
    read(20,1,1);
    checkPointer(.021f,-.021f);
    read(20,-1,-1);
    checkPointer(0,0);
    g.invX = g.invY = -1.f;
    read(20,1,0);
    checkPointer(-.021f,0);
    g.invX = g.invY = 1.f;
    read(15,0,0,kTunaSSRStick);
    read(40,1,.63f);
    checkPointer(.035f,-.0175f);
    for (int i=0;i<600;++i) {
        read(33,.23f,-.22f,0,0,1,-1);
        assert(field(kFsStick)==0 && field(kFsStick+4)==0);
        assert(!field(kSpeed) && !field(kMplsRot) && !field(kMplsRot+4));
        checkPointer(.035f,-.0175f);
    }
    assert(read(16,0,0,kTunaSSUp)==kWUp);
    // Cambios de actor, pausa y vuelta desde la cámara. Ni salto de
    // posición ni impulso al restaurar, incluso con el stick inclinado.
    auto restored = [&] {
        assert(n.mode==Mode::Menu);
        checkPointer(.035f,-.0175f);
        assert(!field(kSpeed) && !field(kVec) && !field(kVec+4));
        assert(!field(kMplsRot) && !field(kMplsRot+4));
    };
    player.ptr=0x80020000;
    player.flags=0x400;
    read(20); restored();
    player.flags=0;
    read(20);
    assert(n.mode==Mode::Foot);
    read(20,0,0,kTunaSSStart); restored();
    read(20);
    read(20,0,0,kTunaSSStart);
    assert(n.mode==Mode::Foot);
    player.camera=2;
    read(16); read(16,1); read(16,1);
    assert(n.mode==Mode::Aim && field(kPos)>.05f);
    player={};
    read(800,1); restored();
    read(33,1); restored();
    read(33); restored();
    read(20,1);
    checkPointer(.056f,-.0175f);
    read(20,0,0,kTunaSSRStick);
    checkPointer(0,0);
    assert(!field(kSpeed));
    // La mira mantiene la ganancia original y la entrada analógica libre.
    player.ptr=0x80020000;
    player.camera=2;
    read(16,1,0,0,0,.85f,.3f);
    assert(n.mode==Mode::Aim && std::fabs(g.yaw+2.2f*kDt)<1e-6f);
    assert(field(kFsStick)==.85f && field(kFsStick+4)==.3f);
}
