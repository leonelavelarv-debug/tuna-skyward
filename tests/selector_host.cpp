// Solo para la prueba del generador SOUP01, sin archivos del juego.
#include <cassert>
#include <unordered_map>
#include "tuna_rel_skyward-soup01.cpp"

static std::unordered_map<uint32_t, uint32_t> words;
uint32_t Memory::Read32(uint32_t addr) { return words[addr]; }
void Memory::Write32(uint32_t addr, uint32_t val) { words[addr] = val; }
uint8_t* Memory::GetPointer(uint32_t addr, size_t size) {
    static uint8_t data[kRelDataHi-kRelDataLo];
    assert(addr >= kRelDataLo && addr+size <= kRelDataHi);
    return data+(addr-kRelDataLo);
}

int main() {
    constexpr uint32_t menu=0x80020000, other=0x80021000;
    Memory::Write32(menu,27);
    Memory::Write32(other,3);
    Memory::Write32(menu+0x10,0x80);
    Memory::Write32(other+0x10,0x80);
    assert(!TunaSS_FileSelect());
    assert(LinkImpl(other) && !TunaSS_FileSelect());
    assert(LinkImpl(menu) && TunaSS_FileSelect());
    assert(UnlinkImpl(other) && TunaSS_FileSelect());
    assert(UnlinkImpl(menu) && !TunaSS_FileSelect());
    assert(LinkImpl(menu) && TunaSS_FileSelect());
    assert(UnlinkImpl(menu) && !TunaSS_FileSelect());
}
