// Perfil natural. Bajo g.mu, en el hilo que solicita la muestra KPAD.
// El invitado conserva el control de inventario, acciones y animaciones.
struct PlayerView {
    uint32_t ptr = 0, ride = 0, state = 0, flags = 0, camera = 0, action = 0;
};
uint32_t SSBe32(const uint8_t* p) {
    return uint32_t(p[0]) << 24 | uint32_t(p[1]) << 16 | uint32_t(p[2]) << 8 | p[3];
}
bool SSAddress(uint32_t addr) {
    return !(addr & 3) && ((addr >= 0x80004000 && addr <= 0x817ffc90) ||
                           (addr >= 0x90000000 && addr <= 0x93fffc90));
}
PlayerView SSActor(uint32_t addr) {
    if (!SSAddress(addr)) return {};
    const auto* p = Memory::GetPointer(addr, 0x370);
    // fBase_c: PLAYER (200), ACTIVE (1), sin petición de borrado, tabla virtual.
    if (!p || SSBe32(p+8) != 0x00c80100 || !SSAddress(SSBe32(p+0x60)) || p[0x339] > 3) return {};
    return {addr, p[0x339], SSBe32(p+0x348), SSBe32(p+0x364), SSBe32(p+0x368), SSBe32(p+0x36c)};
}
PlayerView ReadPlayer(uint32_t sda) {
    // No usar la dirección de SOUE01 en SOUP01. Solo desplazamientos de 16 bits de r13.
    static uint32_t base = 0, slot = 0, retry = 0;
    if (sda != base) { base = sda; slot = retry = 0; }
    if ((sda & 3) || sda < 0x80008000 || sda > 0x817f8000) return {};
    if (slot) {
        const auto* p = Memory::GetPointer(slot, 4);
        const auto a = p ? SSActor(SSBe32(p)) : PlayerView{};
        if (a.ptr) return a;
        slot = 0;
    }
    if (retry) { --retry; return {}; }
    retry = 29;
    const auto* p = Memory::GetPointer(sda-0x8000, 0x10000);
    if (!p) return {};
    PlayerView found{};
    uint32_t candidate = 0;
    for (unsigned i=0; i<0x10000; i+=4) {
        const uint32_t addr = SSBe32(p+i);
        if (!addr || addr == found.ptr) continue;
        const auto a = SSActor(addr);
        if (!a.ptr) continue;
        if (found.ptr) return {}; // dos jugadores distintos durante la transición
        found = a;
        candidate = sda-0x8000+i;
    }
    if (found.ptr) { slot = candidate; retry = 0; }
    return found;
}

enum class Mode { Auto, Menu, Foot, Wheel, Aim, Bird, Fall, Beetle, Swim, Balance, Rope,
                  Cart, Boat, Harp, Dial, Lock, Bomb, Gesture };
// IDs opcionales de la copia local, en hexadecimal igual que en launcher.log.
uint32_t SSActionId(const char* name) {
    const char* value = std::getenv(name);
    if (!value || !*value) return ~0u;
    char* end = nullptr;
    const auto id = std::strtoul(value,&end,16);
    return end != value && !*end && id <= 0xffff ? uint32_t(id) : ~0u;
}
Mode SSConfigured(uint32_t action) {
    struct Entry { uint32_t id; Mode mode; };
    static const Entry entries[] = {
        {SSActionId("TUNA_SS_ACCION_BOMBA"),Mode::Bomb},
        {SSActionId("TUNA_SS_ACCION_GLIFO"),Mode::Lock},
        {SSActionId("TUNA_SS_ACCION_LIRA"),Mode::Harp},
        {SSActionId("TUNA_SS_ACCION_MIRA"),Mode::Aim},
        {SSActionId("TUNA_SS_ACCION_GESTO"),Mode::Gesture}
    };
    for (auto entry : entries) if (entry.id != ~0u && entry.id == action) return entry.mode;
    return Mode::Auto;
}
Mode DetectMode(const PlayerView& p) {
    if (!p.ptr) return Mode::Menu;
    if (p.state & 0x800180u) return Mode::Wheel; // C, alforja, B
    if (p.ride == 1) return Mode::Cart;
    if (p.ride == 2 || p.action == 0x8a) return Mode::Bird;
    if (p.ride == 3) return Mode::Boat;
    const auto overrideMode = SSConfigured(p.action);
    if (overrideMode != Mode::Auto) return overrideMode;
    if (p.action == 0x13) return Mode::Fall;
    if (p.action == 0x86) return Mode::Dial;
    if (p.flags & 0x800000 || p.action == 0x81) return Mode::Balance;
    if (p.flags & 0x430000) return Mode::Rope;
    if (p.flags & 0x40000) return Mode::Swim;
    if (p.camera & 0x10) return Mode::Beetle;
    if (p.action == 0x8d || p.action == 0x8e) return Mode::Gesture;
    if ((p.state & 0x40000) || (p.camera & 0x1c6) || p.action == 0x68) return Mode::Aim;
    if (p.flags & 0x400) return Mode::Menu;
    if (p.state & 0x80000000) return Mode::Gesture;
    return Mode::Foot;
}

struct MenuInput {
    uint32_t last = 0;
    float x = 0, y = 0; // coordenadas KPAD, derecha y abajo positivas
    bool clock = false, blocked = false, leftHeld = false;
};

struct NaturalState {
    MenuInput menu;
    Mode mode = Mode::Auto, forced = Mode::Auto;
    uint32_t player = 0, consumed = 0, prev = 0;
    uint32_t panel = 0;
    bool neutral = false, armed = true, posture = false, high = false, cannon = false, harp = false;
    int shake = 0, pulse = 0;
    float impulse = 0;
    struct Move { float x, y; bool thrust, both; uint32_t ms; };
    Move pending{};
    bool queued = false;
} n;

void NaturalAxes(float cy, float sy, float cp, float sp, V3& x, V3& y) {
    const float c = std::cos(g.roll), s = std::sin(g.roll);
    x = {cy*c - sy*sp*s, cp*s, -sy*c - cy*sp*s};
    y = {-cy*s - sy*sp*c, cp*c, sy*s - cy*sp*c};
}
void SSRadial(float& x, float& y) {
    const float mag = std::sqrt(x*x + y*y);
    const float gain = mag > .18f ? (std::min(1.f,mag)-.18f) / (.82f*mag) : 0;
    x *= gain;
    y *= gain;
}
void SSPoint(float x, float y, bool center) {
    const float gain = .24f + .76f*(x*x+y*y);
    g.yaw = center ? 0 : Clamp(g.yaw-x*gain*2.2f*kDt,-.59f,.59f);
    g.pitch = center ? 0 : Clamp(g.pitch+y*gain*1.8f*kDt,-.445f,.445f);
}
float SSMenuScale() {
    const char* s = std::getenv("TUNA_SS_MENU_VEL");
    if (!s || !*s) return 1.f;
    char* end = nullptr;
    long v = std::strtol(s, &end, 10);
    return end != s && !*end && v >= 30 && v <= 150 ? float(v)*.01f : 1.f;
}

// La pantalla de nombre puede leer el puntero IR o la dirección MotionPlus.
// Invertir la proyección de dPad::ex_c::fn_80056790 (ángulo inicial 0x1200).
// Para un eje: atan2(-Z.x, max(Z.z, cos(a))) / a = x. El denominador
// es común a ambos ejes, incluso cuando se limita cerca de las esquinas.
void SSMenuOrientation(float x, float y) {
    constexpr float a = (2.f*kPi/65536.f)*0x1200;
    const float tx = std::tan(a*x), ty = std::tan(a*y);
    const float d = std::max(std::cos(a), 1.f/std::sqrt(1.f+tx*tx+ty*ty));
    const float zx = -tx*d, zy = -ty*d;
    const float zz = std::sqrt(std::max(0.f,1.f-zx*zx-zy*zy));
    g.yaw = std::atan2(zx,zz);
    g.pitch = std::asin(zy);
}

// Puntero 2D del perfil natural. El tiempo de SDL se integra una sola vez,
// aunque el juego pida varias muestras KPAD entre dos presentaciones.
void SSMenuPoint(TunaSSRaw& r, uint32_t b, uint32_t down, uint32_t hold) {
    static const float scale = SSMenuScale();
    auto& m = n.menu;
    const uint32_t dt = m.clock ? std::min<uint32_t>(r.ms - m.last, 50u) : 16u;
    m.last = r.ms;
    m.clock = true;
    const bool confirm = (hold & (kWA|kWB)) != 0;
    const bool reset = (b & kTunaSSRStick) != 0;
    if (down & kTunaSSRStick) {
        m.x = m.y = 0;
        g.yaw = g.pitch = 0;
    }

    // La navegación nativa repite mientras el Nunchuk esté inclinado.
    // Dar un pulso cardinal por inclinación, sin transformar la cruceta.
    const float lx = r.lx, ly = r.ly;
    r.lx = r.ly = 0;
    const float left = std::max(std::fabs(lx),std::fabs(ly));
    if (left < .32f) m.leftHeld = false;
    if (left >= .70f && !m.leftHeld) {
        m.leftHeld = true;
        if (!confirm && !reset) {
            if (std::fabs(lx) >= std::fabs(ly)) r.lx = lx > 0 ? 1.f : -1.f;
            else r.ly = ly > 0 ? 1.f : -1.f;
        }
    }

    float x = r.rx*g.invX, y = r.ry*g.invY;
    const float mag = std::sqrt(x*x+y*y);
    constexpr float deadzone = .26f;
    if (mag <= deadzone) m.blocked = false;
    else if (confirm || reset || m.leftHeld) m.blocked = true;
    if (n.neutral || confirm || reset || m.blocked || m.leftHeld || mag <= deadzone || !dt) return;

    // Como en Galaxy para KNULLI: la inclinación controla la velocidad en
    // pantalla. Sin aceleración temporal, rebote ni zona muerta en el borde.
    const float radius = (std::min(1.f,mag)-deadzone)/(1.f-deadzone);
    const float speed = (b & kTunaSSRShoulder) ? .16f : 2.4f;
    // Limitar el salto tras un cuadro lento a un 2,5 % de la dimensión.
    const float distance = scale * std::min(.05f, speed*(.001f*dt));
    const float step = std::min(.05f, distance)*radius/mag;
    // Evitar que el ruido transversal haga cambiar de fila al escribir.
    if (std::fabs(x) < .15f*std::fabs(y)) x = 0;
    if (std::fabs(y) < .15f*std::fabs(x)) y = 0;
    const float nx = Clamp(m.x + x*step, -1.f, 1.f);
    const float ny = Clamp(m.y - y*step, -1.f, 1.f);
    if (nx == m.x && ny == m.y) return;
    m.x = nx;
    m.y = ny;
    SSMenuOrientation(nx,ny);
}
void SSTrace(const PlayerView& p, Mode mode) {
    static const bool enabled = [] {
        const auto* s = std::getenv("TUNA_SS_TRAZA");
        return s && std::strcmp(s,"1") == 0;
    }();
    static uint32_t last = ~0u;
    if (!enabled || (mode == n.mode && last == p.action && n.player == p.ptr)) return;
    last = p.action;
    static const char* names[] = {"auto","menu","pie","rueda","apuntar","vuelo","caida","escarabajo",
        "agua","equilibrio","cuerda","vagon","barco","arpa","pedestal","cerradura","bomba","gesto"};
    std::fprintf(stderr,"[ss-pad] modo=%s manual=%d actor=%08x accion=%x montura=%u estado=%08x flags=%08x cam=%08x\n",
                 names[int(mode)], n.forced != Mode::Auto, p.ptr,p.action,p.ride,p.state,p.flags,p.camera);
}

// Mantener derecha y pulsar una tecla. Ninguna de las dos se filtra al juego.
constexpr uint32_t ssLT = 1u<<29, ssRT = 1u<<30;
uint32_t SSOverride(uint32_t keys, uint32_t down) {
    n.consumed &= keys;
    if ((keys & kTunaSSRight) && !(n.consumed & kTunaSSRight)) {
        struct Pair { uint32_t key; Mode mode; };
        static constexpr Pair modes[] = {
            {kTunaSSSouth,Mode::Auto}, {kTunaSSEast,Mode::Bomb}, {kTunaSSWest,Mode::Bird},
            {kTunaSSNorth,Mode::Lock}, {kTunaSSLShoulder,Mode::Foot}, {kTunaSSRShoulder,Mode::Aim},
            {ssLT,Mode::Harp}, {ssRT,Mode::Swim}, {kTunaSSLStick,Mode::Gesture}, {kTunaSSRStick,Mode::Menu}
        };
        for (auto pair : modes) if (down & pair.key) {
            n.forced = pair.mode;
            n.panel = 0;
            n.harp = false;
            n.consumed |= kTunaSSRight | pair.key;
            break;
        }
    }
    return keys & ~n.consumed;
}

uint32_t NaturalStep(TunaSSRaw& r, const PlayerView& p, V3& rot, V3& acc, V3& fsAcc) {
    const uint32_t raw = r.buttons | (r.lt>.5f ? ssLT:0) | (r.rt>.5f ? ssRT:0);
    if (p.ptr != n.player) { n.forced = Mode::Auto; n.harp = false; n.panel = 0; }
    const bool rightTap = (n.prev & kTunaSSRight) && !(raw & kTunaSSRight);
    const uint32_t b = SSOverride(raw, raw & ~g.prevRaw);
    g.prevRaw = raw;
    const uint32_t down = b & ~n.prev;
    n.prev = b;
    const bool rt = b & ssRT, cancel = b & (kTunaSSEast|ssLT);
    const bool quit = (b & (kTunaSSStart|kTunaSSBack)) == (kTunaSSStart|kTunaSSBack);
    Mode mode = DetectMode(p);
    // El actor puede seguir a pie durante una pausa. Recordar el botón que la abrió.
    const bool shortcuts = (mode == Mode::Foot && !n.panel && n.forced == Mode::Auto)
        || n.forced == Mode::Foot;
    const bool leftKey = shortcuts || n.panel == kW1;
    const bool rightKey = shortcuts || n.panel == kW2;
    const uint32_t panelKey = (down & kTunaSSStart) ? kWPlus :
                              (down & kTunaSSLeft) ? kW1 : rightTap ? kW2 : 0;
    if (cancel || quit || (mode != Mode::Foot && mode != Mode::Menu)) n.panel = 0;
    else if ((shortcuts || n.panel) && panelKey && n.forced == Mode::Auto && (!n.panel || panelKey == n.panel))
        n.panel = n.panel ? 0 : panelKey;
    if (n.panel) mode = Mode::Menu;
    if ((mode == Mode::Foot || n.harp) && (down & kTunaSSUp)) n.harp = !n.harp;
    if (cancel || n.panel || (mode != Mode::Foot && mode != Mode::Gesture && mode != Mode::Menu)) n.harp = false;
    if (n.harp) mode = Mode::Harp;
    if (n.forced != Mode::Auto && mode != Mode::Wheel) mode = n.forced;
    if (quit) mode = Mode::Menu;

    float x = r.rx*g.invX, y = r.ry*g.invY, lx = r.lx, ly = r.ly;
    const float mag2 = x*x+y*y;
    SSRadial(x,y);
    SSRadial(lx,ly);
    const bool center = mag2 <= .25f*.25f;
    const bool changed = mode != n.mode || p.ptr != n.player;
    // Un R2 mantenido al entrar en la mira no debe confirmar el diálogo ni usar un objeto.
    if (changed && rt && !(down & ssRT) && (mode == Mode::Aim || mode == Mode::Menu))
        n.consumed |= ssRT;
    SSTrace(p,mode);
    if (changed) {
        // No generar velocidad angular artificial al pasar de un modo a otro.
        n.neutral = !center && (n.mode == Mode::Wheel || n.mode == Mode::Foot || n.mode == Mode::Gesture);
        g.pitch = g.yaw = 0;
        g.roll = 0;
        n.armed = center;
        n.posture = n.high = n.queued = n.cannon = false;
        n.shake = n.pulse = 0;
        n.player = p.ptr;
        n.mode = mode;
        n.menu = {};
        // No convertir el movimiento a pie en una selección de menú.
        if (mode == Mode::Menu && p.ptr) n.menu.leftHeld = true;
        g.sw = {};
    }
    const float yaw = g.yaw, pitch = g.pitch, roll = g.roll;
    uint32_t hold = 0;
    if (b & kTunaSSSouth) hold |= kWA;
    if (cancel) hold |= kWB;
    if (b & kTunaSSWest) hold |= kWC;
    if (b & kTunaSSLShoulder) hold |= kWZ;
    if (b & kTunaSSStart) hold |= kWPlus;
    if (b & kTunaSSBack) hold |= kWMinus;
    if (b & kTunaSSGuide) hold |= kWHome;
    if (b & kTunaSSUp) hold |= kWUp;
    if (b & kTunaSSDown) hold |= kWDown;
    if (b & kTunaSSLeft) hold |= leftKey ? kW1:kWLeft;
    if (rightTap) hold |= rightKey ? kW2:kWRight;
    if (quit) hold = 0;
    if (center) { n.armed = true; n.neutral = false; }
    const bool flick = n.armed && mag2 >= .78f*.78f;
    if (flick) n.armed = false;
    auto pulse = [](float dir) { n.pulse = 4; n.impulse = dir; };
    auto steer = [&] {
        g.roll = Approach(g.roll,-lx*1.12f,.4f);
        g.pitch = Approach(g.pitch,ly*1.05f,.4f);
    };
    auto aim = [&] {
        if (rt && !(n.consumed & ssRT)) hold |= kWA;
        SSPoint(n.neutral ? 0:x,n.neutral ? 0:y,down & kTunaSSRStick);
    };
    switch (mode) {
    case Mode::Menu:
        if (rt && !(n.consumed & ssRT) && !quit) hold |= kWA;
        SSMenuPoint(r,b,down,hold);
        break;
    case Mode::Aim:
        aim();
        break;
    case Mode::Wheel:
        if (p.state & (1u<<23)) { x = lx; y = ly; r.lx = r.ly = 0; }
        if (x*x+y*y > .04f) { g.yaw = -.59f*x; g.pitch = .445f*y; }
        break;
    case Mode::Bird:
        hold &= ~kWA;
        if (down & kTunaSSSouth) pulse(1);
        if (rt) hold |= kWA;
        steer();
        break;
    case Mode::Fall:
    case Mode::Beetle:
    case Mode::Swim:
        steer();
        if (mode == Mode::Swim && (down & kTunaSSRShoulder)) n.shake = 4;
        if (rt && mode == Mode::Beetle) hold |= kWA;
        break;
    case Mode::Cart:
        g.roll = Approach(g.roll,-lx*1.18f,.5f);
        if (down & ssRT) pulse(1);
        break;
    case Mode::Boat:
        if (down & kTunaSSEast) { n.cannon = !n.cannon; g.yaw = g.pitch = g.roll = 0; }
        if (n.cannon) aim(); else steer();
        break;
    case Mode::Balance:
        g.pitch = 1.48f;
        g.roll = Approach(g.roll,-x*1.18f,.45f);
        break;
    case Mode::Rope:
        if (down & ssRT) pulse(1);
        break;
    case Mode::Harp:
        if (rt) hold |= kWA;
        g.yaw = -x*1.1f;
        break;
    case Mode::Dial:
        if (rt) hold |= kWA;
        g.pitch = y*1.55f;
        if (flick && y<-.5f) pulse(-1);
        break;
    case Mode::Lock:
        hold &= ~(kWZ|kWC);
        if (b & kTunaSSNorth) hold |= kWZ;
        if (b & kTunaSSWest) { hold |= kWC; g.pitch = g.yaw = g.roll = 0; }
        else {
            g.yaw -= x*2.7f*kDt;
            g.pitch += y*2.7f*kDt;
            g.roll += ((b & kTunaSSLShoulder ? 1:0)-(b & kTunaSSRShoulder ? 1:0))*2.7f*kDt;
        }
        break;
    case Mode::Bomb:
        if (std::fabs(y) > .25f) g.pitch = y*1.4f;
        if (down & ssRT) pulse(g.pitch < 0 ? 1:-1);
        break;
    case Mode::Gesture:
    case Mode::Foot: {
        const bool foot = mode == Mode::Foot;
        if (foot && (down & kTunaSSRShoulder)) n.shake = 4;
        const bool blocked = (b & (kTunaSSStart|kTunaSSBack|kTunaSSWest)) || cancel;
        if (n.posture && !rt) {
            n.posture = false;
            n.armed = center;
            n.high = (p.state & (1u<<20)) != 0;
        }
        if (rt || blocked) {
            n.armed = center;
            n.queued = false;
            g.sw = {};
            if (rt && !blocked) {
                n.posture = true;
                if (!center) {
                    g.yaw = -x*1.45f;
                    g.pitch = y*1.56f;
                    n.high = false;
                }
            } else if (blocked) { n.high = false; n.posture = false; }
            break;
        }
        n.posture = false;
        const bool stick = foot && (down & kTunaSSRStick);
        if (foot && (b & kTunaSSRStick)) n.armed = false;
        const bool left = foot && (down & kTunaSSLStick);
        const bool finish = left && (hold & kWZ);
        const bool spin = foot && ((down & kTunaSSNorth) || left);
        if ((flick && !(foot && (b & kTunaSSRStick))) || stick || spin) {
            const float a = std::round(std::atan2(y,x)*4/kPi)*kPi/4;
            n.pending = {spin ? (left ? 0.f:1.f) : -std::cos(a), spin ? (left ? -1.f:0.f):std::sin(a),
                         stick || finish, spin, r.ms};
            n.high = false;
            n.queued = true;
        }
        if (n.queued && !g.sw.len) {
            const auto& q = n.pending;
            if (r.ms-q.ms <= 180) StartSwing(q.x,q.y,q.thrust,q.both);
            n.queued = false;
        }
        if (!g.sw.len && !n.high) {
            g.yaw = Approach(g.yaw,0,.25f);
            g.pitch = Approach(g.pitch,0,.25f);
        }
        break;
    }
    case Mode::Auto: break;
    }
    V3 a{}, fa{};
    if (n.shake) { fa.x = n.shake>2 ? 3.2f:-3.2f; --n.shake; }
    if (n.pulse) { a.y = (n.pulse>2 ? 4.f:-4.f)*n.impulse; --n.pulse; }
    rot = {-(g.pitch-pitch)/(2*kPi*kDt),(g.yaw-yaw)/(2*kPi*kDt),(g.roll-roll)/(2*kPi*kDt)};
    // Recentrar el cursor no debe disparar un gesto lateral de dPadNav.
    if (mode == Mode::Menu && (down & kTunaSSRStick)) rot = {};
    if (g.sw.len) {
        auto& s = g.sw;
        const float amp = s.frame < 2 ? 4.f : s.frame < 4 ? -4.5f:0.f;
        if (s.stab) a.z = amp;
        else {
            const float t = (s.frame+1.f)/s.len;
            g.yaw = Approach(s.yaw0,s.yaw1,t);
            g.pitch = Approach(s.pitch0,s.pitch1,t);
            // Evitar medir el salto hasta la posición de arranque como un gesto inverso.
            rot = {-4.f*s.my,4.f*s.mx,0};
            a.x = s.mx*amp;
            a.y = s.my*amp;
        }
        if (s.spin) fa = a;
        if (++s.frame == s.len) s = {};
    }
    const float cp = std::cos(g.pitch);
    acc = {-a.x-cp*std::sin(g.roll),-a.y-cp*std::cos(g.roll),-a.z-std::sin(g.pitch)};
    fsAcc = {-fa.x,-1-fa.y,-fa.z};
    return hold;
}
