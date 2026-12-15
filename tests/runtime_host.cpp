// Pruebas del código C++ generado con una instantánea y una NAND sintéticas.
#include <cassert>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <sys/resource.h>
#include "tuna_ss_input.h"

struct CpuContext { uint32_t gpr[32]{}; };
struct TranslatedFunctionRegistry { static bool FindByAddressPtr(uint32_t) { return false; } };
void InvokeIndirectCpu(uint32_t, CpuContext*) {}
static uint32_t words[256]{};
struct Memory {
    static uint8_t* GetPointer(uint32_t a, size_t size) {
        static uint8_t ram[0x30000]{};
        const uint32_t off = a - 0x80000000u;
        return off < sizeof(ram) && size <= sizeof(ram)-off ? ram+off : nullptr;
    }
    static void Write32(uint32_t addr, uint32_t value) { words[addr / 4] = value; }
    static void Write8(uint32_t, uint8_t) {}
};
static bool filesOpen = false;
extern "C" bool TunaSS_FileSelect() { return filesOpen; }
static int reads = 0;
static TunaSSRaw raw{};
extern "C" void TunaSS_ReadRaw(TunaSSRaw* out, bool) { ++reads; *out = raw; }
#include "runtime.inc"

const std::filesystem::path& GetNandBasePath() {
    static const std::filesystem::path root = "NAND";
    return root;
}
extern "C" const char* DVDResolveHostPathForTest(const char* path) { return path; }

#include "natural_cases.inc"
#include "menu_cases.inc"

int main() {
    setenv("TUNA_SS_ESPADA", "botones", 1);
    CpuContext ctx;
    raw.buttons = kTunaSSSouth;
    raw.rt = 1;
    assert(ReadImpl(&ctx, 0, 4, 0, 0) == 0 && reads == 0);
    for (int i = 0; i < 8; ++i) {
        if (i == 2) raw.rt = 0;
        assert(ReadImpl(&ctx, 0, 4, 1, 0) == 1 && reads == i + 1);
        assert(words[1] == 0 && words[2] == 0);
        if (!i) assert(g.sw.stab);
    }
    raw.buttons = 0;
    ReadImpl(&ctx, 0, 4, 1, 0);
    raw.buttons = kTunaSSSouth;
    ReadImpl(&ctx, 0, 4, 1, 0);
    assert(words[1] == kWA && words[2] == kWA);

    NaturalCases(ctx);
    MenuCases();
    namespace fs = std::filesystem;
    const fs::path dest = "NAND/tmp/rels.arc";
    std::ofstream("src") << "abc";
    assert(TunaSSCopyDiscToNand("src", "/tmp/rels.arc"));
    assert(fs::file_size(dest) == 32);
    assert(!TunaSSCopyDiscToNand("missing", "/tmp/rels.arc"));
    assert(!TunaSSCopyDiscToNand("src", "/../fuera"));
    fs::create_directory_symlink("..", "NAND/link");
    assert(!TunaSSCopyDiscToNand("src", "/link/fuera"));
    assert(!fs::exists("fuera"));
    std::ofstream("src") << std::string(70000, 'x');
    // Simular un fallo a mitad de escritura sin llenar el disco.
    std::signal(SIGXFSZ, SIG_IGN);
    const rlimit limit{1024, 1024};
    assert(setrlimit(RLIMIT_FSIZE, &limit) == 0);
    assert(!TunaSSCopyDiscToNand("src", "/tmp/rels.arc"));
    std::ifstream in(dest);
    const std::string data(std::istreambuf_iterator<char>{in}, {});
    assert(data == "abc" + std::string(29, '\0'));
    for (auto& entry : fs::directory_iterator("NAND/tmp")) assert(entry.path() == dest);
}
