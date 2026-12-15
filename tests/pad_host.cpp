// SDL simulado. SDL emite eventos separados para X e Y, incluso con un único gesto.
#include <algorithm>
#include <cassert>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include "tuna_ss_input.h"
using Uint32 = uint32_t;
using Uint8 = uint8_t;
struct SDL_GameController {} pad;
SDL_GameController* g_ports[] = {&pad};
std::mutex g_padMutex;
bool g_keyboard = true, g_swapAB = false;
int InstanceId(SDL_GameController*) { return 7; }
enum SDL_GameControllerButton {
    SDL_CONTROLLER_BUTTON_A, SDL_CONTROLLER_BUTTON_B, SDL_CONTROLLER_BUTTON_X, SDL_CONTROLLER_BUTTON_Y,
    SDL_CONTROLLER_BUTTON_BACK, SDL_CONTROLLER_BUTTON_GUIDE, SDL_CONTROLLER_BUTTON_START,
    SDL_CONTROLLER_BUTTON_LEFTSTICK, SDL_CONTROLLER_BUTTON_RIGHTSTICK,
    SDL_CONTROLLER_BUTTON_LEFTSHOULDER, SDL_CONTROLLER_BUTTON_RIGHTSHOULDER,
    SDL_CONTROLLER_BUTTON_DPAD_UP, SDL_CONTROLLER_BUTTON_DPAD_DOWN,
    SDL_CONTROLLER_BUTTON_DPAD_LEFT, SDL_CONTROLLER_BUTTON_DPAD_RIGHT
};
enum SDL_GameControllerAxis {
    SDL_CONTROLLER_AXIS_LEFTX, SDL_CONTROLLER_AXIS_LEFTY, SDL_CONTROLLER_AXIS_RIGHTX,
    SDL_CONTROLLER_AXIS_RIGHTY, SDL_CONTROLLER_AXIS_TRIGGERLEFT, SDL_CONTROLLER_AXIS_TRIGGERRIGHT
};
enum { SDL_QUIT, SDL_CONTROLLERBUTTONDOWN, SDL_CONTROLLERBUTTONUP,
       SDL_CONTROLLERAXISMOTION, SDL_CONTROLLERDEVICEREMOVED };
struct SDL_Event {
    int type;
    struct { uint32_t timestamp; } common;
    struct { int which, button; } cbutton;
    struct { int which, axis, value; } caxis;
    struct { int which; } cdevice;
};
#include "keys.inc"
Uint8 keys[256]{}, buttons[256]{};
int SDL_GameControllerGetButton(SDL_GameController*,int b) { return buttons[b]; }
int SDL_GameControllerGetAxis(SDL_GameController*,int) { return 0; }
Uint8* SDL_GetKeyboardState(int* count) { *count=256; return keys; }
uint32_t now = 10, quits = 0;
Uint32 SDL_GetTicks() { return now; }
int SDL_PushEvent(SDL_Event* e) { assert(e->type==SDL_QUIT); ++quits; return 1; }
void SDL_Log(const char*) {}
#include "pad.inc"

int main() {
    const bool natural = !std::strcmp(std::getenv("TUNA_SS_ESPADA"),"natural");
    const char* profile=std::getenv("TUNA_PAD_LAYOUT");
    const bool named=profile && (!std::strcmp(profile,"nintendo") || !std::strcmp(profile,"xbox"));
    const bool nin=named ? !std::strcmp(profile,"nintendo") : natural;
    const bool debug = !std::strcmp(std::getenv("TUNA_DEBUG"),"1");
    buttons[SDL_CONTROLLER_BUTTON_A]=buttons[SDL_CONTROLLER_BUTTON_RIGHTSTICK]=1;
    buttons[SDL_CONTROLLER_BUTTON_LEFTSTICK]=1;
    TunaSS_CaptureRawLocked(&pad);
    TunaSSRaw out{};
    TunaSS_ReadRaw(&out);
    assert(out.buttons == ((nin?kTunaSSEast:kTunaSSSouth) | (debug?0:(kTunaSSRStick|kTunaSSLStick))));
    assert(SSPadBit(SDL_CONTROLLER_BUTTON_B)==(nin?kTunaSSSouth:kTunaSSEast));
    assert(SSPadBit(SDL_CONTROLLER_BUTTON_X)==(nin?kTunaSSNorth:kTunaSSWest));
    assert(SSPadBit(SDL_CONTROLLER_BUTTON_Y)==(nin?kTunaSSWest:kTunaSSNorth));
    g_swapAB = true;
    assert(SSPadBit(SDL_CONTROLLER_BUTTON_B)==((named ? nin : !natural)?kTunaSSSouth:kTunaSSEast));
    g_swapAB = false;
    keys[SDL_SCANCODE_E]=keys[SDL_SCANCODE_W]=1;
    TunaSS_CaptureRawLocked(nullptr);
    TunaSS_ReadRaw(&out);
    assert(out.buttons==(kTunaSSRStick|kTunaSSLStick));
    keys[SDL_SCANCODE_RETURN]=keys[SDL_SCANCODE_Q]=1;
    TunaSS_CaptureRawLocked(nullptr);
    now+=1499; TunaSS_CaptureRawLocked(nullptr); assert(quits==0);
    now++; TunaSS_CaptureRawLocked(nullptr); TunaSS_CaptureRawLocked(nullptr); assert(quits==1);
    if (!natural) {
        TunaSS_ReadRaw(&out,true);
        assert(out.ms==now);
        return 0;
    }
    ssInputs={};
    SDL_Event e{};
    e.type=SDL_CONTROLLERAXISMOTION;
    e.common.timestamp=now;
    e.caxis={8,SDL_CONTROLLER_AXIS_RIGHTX,32767};
    SSEventLocked(e);
    assert(!ssInputs.size);
    e.caxis.which=7;
    SSEventLocked(e);
    e.caxis={7,SDL_CONTROLLER_AXIS_RIGHTY,-32768}; SSEventLocked(e);
    e.caxis={7,SDL_CONTROLLER_AXIS_RIGHTX,0}; SSEventLocked(e);
    e.caxis={7,SDL_CONTROLLER_AXIS_RIGHTY,0}; SSEventLocked(e);
    now+=100;
    TunaSS_ReadRaw(&out); assert(out.rx==1 && out.ry==1);
    TunaSS_ReadRaw(&out); assert(out.rx==0 && out.ry==0);
    // Pico, pulsación breve y retorno a reposo durante un cuadro lento.
    // El menú conserva A y su liberación, sin mover el cursor tras soltarlo.
    e.common.timestamp=now;
    e.caxis={7,SDL_CONTROLLER_AXIS_RIGHTX,32767}; SSEventLocked(e);
    e.type=SDL_CONTROLLERBUTTONDOWN;
    e.cbutton={7,nin ? SDL_CONTROLLER_BUTTON_B : SDL_CONTROLLER_BUTTON_A}; SSEventLocked(e);
    e.type=SDL_CONTROLLERBUTTONUP; SSEventLocked(e);
    e.type=SDL_CONTROLLERAXISMOTION;
    e.caxis={7,SDL_CONTROLLER_AXIS_RIGHTX,0}; SSEventLocked(e);
    now+=64;
    TunaSS_ReadRaw(&out,true);
    assert(out.rx==0 && out.buttons==kTunaSSSouth && out.ms==now);
    TunaSS_ReadRaw(&out,true);
    assert(out.rx==0 && !out.buttons);
    TunaSS_ReadRaw(&out,true);
    assert(out.rx==0 && !ssInputs.size);
    e.type=SDL_CONTROLLERBUTTONDOWN;
    e.cbutton={7,nin ? SDL_CONTROLLER_BUTTON_B : SDL_CONTROLLER_BUTTON_A}; SSEventLocked(e);
    e.type=SDL_CONTROLLERBUTTONUP; SSEventLocked(e);
    TunaSS_ReadRaw(&out); assert(out.buttons==kTunaSSSouth);
    TunaSS_ReadRaw(&out); assert(!out.buttons);
    for (int i=0;i<50;++i) {
        e.type=i%2?SDL_CONTROLLERBUTTONUP:SDL_CONTROLLERBUTTONDOWN;
        SSEventLocked(e);
        assert(ssInputs.size<=12);
    }
    now+=300;
    TunaSS_ReadRaw(&out); assert(!out.buttons && !ssInputs.size);
    e.type=SDL_CONTROLLERBUTTONDOWN; SSEventLocked(e);
    e.type=SDL_CONTROLLERDEVICEREMOVED; e.cdevice.which=7; SSEventLocked(e);
    TunaSS_ReadRaw(&out); assert(!out.buttons);
}
