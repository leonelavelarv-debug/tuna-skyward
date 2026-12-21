"""Cambios de rendimiento de la fase de optimización (docs/OPTIMIZACION.md).

ss_runtime.py los aplica a su copia del runtime y de tuna_gx. Cada uno es
opcional: si una ancla no aparece, se avisa y la copia queda como antes.

* Hilo GX (TUNA_SS_GXHILO=1, ver ss_gxhilo.h): pipe.cpp publica los bytes en
  un anillo y el hilo "tuna-gx" corre gpu::process; gx_tuna.cpp espera a ese
  hilo en draw done, token del PE y GXCopyDisp. Sin la variable, todo igual.
  Las ráfagas del pipe (GX_HLE_FIFO_WriteBurst) van en bloque en los dos modos.
* Opciones del código traducido (MKW_SS_TRADUCIDO_OPCIONES en
  PublicProducts.cmake), para O3 y PGO desde compilar_aarch64.sh.
* Perfil PGO: host.cpp lo guarda cada 2 minutos si el binario está
  instrumentado (ss_pgo.h).
* Reverberación (TUNA_SS_REVERB=0): la reverberación nativa del runtime
  (hle/audio/ax_effects.cpp) devuelve silencio.
"""
import os
import re


def _rd(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _wr(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def apply_edits(code, edits):
    """Aplica (vieja, nueva) en orden. Devuelve (código, None) o (original, primera ancla que falta)."""
    work = code
    for old, new in edits:
        if work.count(old) != 1:
            return code, old.strip().splitlines()[0]
        work = work.replace(old, new)
    return work, None


# --------------------------------------------------------------- hilo GX --
GXHILO_PIPE_EDITS = (
    ('#include "tuna_gx.h"\n',
     '#include "tuna_gx.h"\n#include "ss_gxhilo.h"\n\n#ifdef __linux__\n#include <pthread.h>\n#endif\n'),
    ('bool sInFlush;\n}  // namespace\n',
     """bool sInFlush;

// tuna-skyward: hilo GX (TUNA_SS_GXHILO).
constexpr size_t kSsRingSize = 32u << 20;
size_t ssGxProcess(const uint8_t* data, size_t len) {
    PortHostAllocScope hostAlloc;
    int64_t t0 = port_host_time_ns();
    size_t used = gpu::process(data, len, false);
    port_perf_record(port_host_time_ns() - t0);
    return used;
}
}  // namespace

extern "C" __attribute__((weak)) void port_tuna_prof_thread(const char* name);

namespace {
void ssGxThreadInit() {
#ifdef __linux__
    pthread_setname_np(pthread_self(), "tuna-gx");
#endif
    if (port_tuna_prof_thread) port_tuna_prof_thread("gx");
}
}  // namespace
"""),
    ('extern "C" void __PortGXFifoFlush(void) {\n    if (!sStaging || sInFlush) return;\n',
     """extern "C" void __PortGXFifoFlush(void) {
    if (ss_gxhilo::active()) {
        ss_gxhilo::pipe().publish(__PortGXFifoPtr, __PortGXFifoLimit);
        return;
    }
    if (!sStaging || sInFlush) return;
"""),
    ('extern "C" void __PortGXFifoOverflow(void) {\n',
     """extern "C" void __PortGXFifoOverflow(void) {
    if (ss_gxhilo::active()) {
        ss_gxhilo::pipe().overflow(__PortGXFifoPtr, __PortGXFifoLimit);
        return;
    }
"""),
    ('extern "C" void tuna_gx_init(void) {\n    if (sStaging) return;\n',
     """extern "C" void tuna_gx_init(void) {
    if (sStaging) return;
    if (ss_gxhilo::requested()) {
        gpu::gArraysBigEndian = true;  // memoria del invitado: big-endian
        port_gx_use_recorder_backend();
        sStaging = (uint8_t*)port_host_alloc(kSsRingSize, 64);
        ss_gxhilo::pipe().start(sStaging, kSsRingSize, ssGxProcess, ssGxThreadInit, __PortGXFifoPtr, __PortGXFifoLimit);
        port_log("[ss-gxhilo-inicio] GX en su propio hilo, anillo de %zu MiB", kSsRingSize >> 20);
        return;
    }
"""),
    ('extern "C" void tuna_gx_pipe_bytes(const uint8_t* data, size_t n) {\n'
     '    for (size_t i = 0; i < n; i++) __PortGXFifo_u8(data[i]);\n}\n',
     """extern "C" void tuna_gx_pipe_bytes(const uint8_t* data, size_t n) {
    // tuna-skyward: en bloque, hasta el límite de la FIFO cada vez.
    while (n) {
        const ptrdiff_t room = __PortGXFifoLimit - __PortGXFifoPtr;
        if (room <= 0) {
            __PortGXFifoOverflow();
            continue;
        }
        const size_t k = n < (size_t)room ? n : (size_t)room;
        memcpy(__PortGXFifoPtr, data, k);
        __PortGXFifoPtr += k;
        data += k;
        n -= k;
        __PortGXFifoCheck();
    }
}
"""),
    ('extern "C" void tuna_gx_end_frame(void) {\n',
     """extern "C" void tuna_gx_end_frame(void) {
    if (ss_gxhilo::active()) {
        ss_gxhilo::pipe().op(__PortGXFifoPtr, __PortGXFifoLimit, port_gx_recorder_end_frame);
        return;
    }
"""),
    ('extern "C" uint64_t tuna_gx_recording_frame(void) { return port_gx_recording_frame(); }\n',
     """extern "C" uint64_t tuna_gx_recording_frame(void) { return port_gx_recording_frame(); }

// tuna-skyward: sincronía con el hilo GX (no hacen nada sin TUNA_SS_GXHILO).
extern "C" int tuna_gx_async(void) { return ss_gxhilo::active() ? 1 : 0; }

extern "C" void tuna_gx_sync(void) {
    if (ss_gxhilo::active()) ss_gxhilo::pipe().sync(__PortGXFifoPtr, __PortGXFifoLimit);
}

// reason: 1 token del PE, 2 draw done (para el registro).
extern "C" void tuna_gx_sync_from(int reason) {
    if (ss_gxhilo::active()) ss_gxhilo::pipe().sync(__PortGXFifoPtr, __PortGXFifoLimit, reason);
}

extern "C" void tuna_gx_frame_boundary(void) {
    if (!ss_gxhilo::active()) return;
    ss_gxhilo::pipe().frame(__PortGXFifoPtr, __PortGXFifoLimit);
    static unsigned frames = 0;
    if (++frames % 300 == 0) {
        const ss_gxhilo::Pipe::Stats st = ss_gxhilo::pipe().takeStats();
        port_log("[ss-gxhilo] cuadros=300 paquetes=%llu espera_juego_ms=%.1f sync=%llu vueltas=%llu a_medias=%llu "
                 "sync_token=%llu espera_token_ms=%.1f sync_drawdone=%llu espera_drawdone_ms=%.1f",
                 (unsigned long long)st.packets, st.waitNs / 1e6, (unsigned long long)st.syncs,
                 (unsigned long long)st.wraps, (unsigned long long)st.carries,
                 (unsigned long long)st.syncByReason[1], st.syncWaitNs[1] / 1e6,
                 (unsigned long long)st.syncByReason[2], st.syncWaitNs[2] / 1e6);
    }
}
"""),
)

GXHILO_HEADER_EDITS = (
    ('void tuna_gx_flush(void);\n',
     """void tuna_gx_flush(void);

// tuna-skyward (TUNA_SS_GXHILO): 1 si GX corre en su propio hilo; esperar a
// que procese todo lo mandado; límite de un cuadro de adelanto (GXCopyDisp).
int tuna_gx_async(void);
void tuna_gx_sync(void);
void tuna_gx_sync_from(int reason);  // 1 token del PE, 2 draw done
void tuna_gx_frame_boundary(void);
"""),
)


def gxhilo_tuna(src):
    """{ruta relativa en tuna_gx: código} para pipe.cpp y tuna_gx.h, o (None, motivo)."""
    out = {}
    for rel, edits in (("src/pipe.cpp", GXHILO_PIPE_EDITS), ("include/tuna_gx.h", GXHILO_HEADER_EDITS)):
        path = os.path.join(src, *rel.split("/"))
        if not os.path.isfile(path):
            return None, rel
        code, missing = apply_edits(_rd(path), edits)
        if missing:
            return None, "%s: %s" % (rel, missing)
        out[rel] = code
    return out, None


GXHILO_RUNTIME_EDITS = (
    ('extern "C" void GX_HLE_FIFO_WriteBurst(const uint8_t* data, uint32_t sizeBytes) {\n'
     '    for (uint32_t i = 0; i < sizeBytes; i++) pipeWrite(data[i], 1);\n}\n',
     """extern "C" void GX_HLE_FIFO_WriteBurst(const uint8_t* data, uint32_t sizeBytes) {
    // tuna-skyward: en bloque si no se está grabando una lista de display.
    if (!sDl.active) {
        if (!sMemoryBound) bindMemory();
        tuna_gx_pipe_bytes(data, sizeBytes);
        return;
    }
    for (uint32_t i = 0; i < sizeBytes; i++) pipeWrite(data[i], 1);
}
"""),
    ('    if (!isGxReg(addr)) return false;\n    refreshGxRegs();\n    const uint32_t off = addr - kGxRegBase;\n',
     """    if (!isGxReg(addr)) return false;
    // tuna-skyward: el token del PE es del hilo GX: esperar a que termine.
    if (((addr - kGxRegBase) & ~3u) == 0x100Cu) tuna_gx_sync_from(1);
    refreshGxRegs();
    const uint32_t off = addr - kGxRegBase;
"""),
    ('    tuna_gx_flush();\n    TunaGx_AfterFlush();\n    GX__FinishInterruptHandler_8016ed94();\n}\n',
     """    tuna_gx_flush();
    tuna_gx_sync_from(2);  // tuna-skyward: con el hilo GX, esperar a que termine
    TunaGx_AfterFlush();
    GX__FinishInterruptHandler_8016ed94();
}
"""),
)
GXHILO_COPYDISP_RX = re.compile(r'(    MKW_GUEST_NEXT\([0-9A-Fa-f]{8}\)\(ctx\);\n    if \(!sDl\.active\) \{\n)')
GXHILO_COPYDISP_NEW = """        // tuna-skyward: con el hilo GX, no más de un cuadro de adelanto, y el
        // draw done que el hilo GX ya marcó llega como interrupción.
        if (tuna_gx_async()) {
            tuna_gx_frame_boundary();
            TunaGx_AfterFlush();
            if (sFinishPending.load() && OS_HLE_InterruptsEnabled()) GX__FinishInterruptHandler_8016ed94();
        }
"""


def gxhilo_runtime(dst_rt):
    """hle/gx_tuna/gx_tuna.cpp del runtime del juego. Devuelve el estado para el informe."""
    path = os.path.join(dst_rt, "src", "hle", "gx_tuna", "gx_tuna.cpp")
    if not os.path.isfile(path):
        return "sin cambiar (no hay hle/gx_tuna/gx_tuna.cpp)"
    code = _rd(path)
    if "tuna_gx_frame_boundary" in code:
        return "ya estaba"
    work, missing = apply_edits(code, GXHILO_RUNTIME_EDITS)
    if missing:
        return "**no aplicado**: gx_tuna.cpp cambió (%s)" % missing
    if len(GXHILO_COPYDISP_RX.findall(work)) != 1:
        return "**no aplicado**: gx_tuna.cpp cambió (GXCopyDisp)"
    work = GXHILO_COPYDISP_RX.sub(lambda m: m.group(1) + GXHILO_COPYDISP_NEW, work)
    _wr(path, work)
    return "draw done, token del PE y GXCopyDisp esperan al hilo GX (TUNA_SS_GXHILO=1); ráfagas en bloque"


# ------------------------------------------------- código traducido / PGO --
TRADUCIDO_OLD = "        -O2 ${MKW_TRANSLATED_PPC_FP_OPTIONS} -fno-slp-vectorize -w -pipe\n"
TRADUCIDO_NEW = ("        -O2 ${MKW_TRANSLATED_PPC_FP_OPTIONS} -fno-slp-vectorize -w -pipe\n"
                 "        # tuna-skyward: O3 o PGO desde scripts/compilar_aarch64.sh (van después: ganan)\n"
                 "        ${MKW_SS_TRADUCIDO_OPCIONES}\n")
TRADUCIDO_CACHE = ('function(mkw_apply_translated_compile_options target)\n',
                   'set(MKW_SS_TRADUCIDO_OPCIONES "" CACHE STRING\n'
                   '    "tuna-skyward: opciones extra del código traducido (lista de CMake)")\n\n'
                   'function(mkw_apply_translated_compile_options target)\n')


def traducido_cmake(dst_rt):
    path = os.path.join(dst_rt, "cmake", "PublicProducts.cmake")
    if not os.path.isfile(path):
        return "sin cambiar (no hay cmake/PublicProducts.cmake)"
    code = _rd(path)
    if "MKW_SS_TRADUCIDO_OPCIONES" in code:
        return "ya estaba"
    work, missing = apply_edits(code, ((TRADUCIDO_OLD, TRADUCIDO_NEW), TRADUCIDO_CACHE))
    if missing:
        return "**no aplicado**: PublicProducts.cmake cambió (%s)" % missing
    _wr(path, work)
    return "MKW_SS_TRADUCIDO_OPCIONES (O3, PGO)"


PGO_HOST_EDITS = (
    ('#include "gl_shadergen.h"\n', '#include "gl_shadergen.h"\n#include "ss_pgo.h"\n'),
    ('    port_tuna_prof_thread("principal");\n',
     '    port_tuna_prof_thread("principal");\n    ss_pgo::start();\n'),
    ('        port_tuna_prof_report(20.0);\n',
     '        port_tuna_prof_report(20.0);\n        ss_pgo::tick();\n'),
)


def pgo_host(host_text):
    """host.cpp con el volcado del perfil PGO. (texto, None) o (original, motivo)."""
    return apply_edits(host_text, PGO_HOST_EDITS)


# ---------------------------------------------------------- reverberación --
# El runtime ya hace la reverberación estándar en nativo
# (hle/audio/ax_effects.cpp, AXFXReverbStdExpCallback_8012b830: dirección de
# MKW, movida a la de Skyward Sword). Es el ~3.6 % del hilo del juego del
# perfil. Con TUNA_SS_REVERB=0 devuelve silencio en las tres salidas
# (izquierda, derecha, surround: 96 muestras int32) y no renderiza el eco.
REVERB_OLD = ('extern "C" void AXFXReverbStdExpCallback_8012b830(CpuContext* ctx) {\n'
              '    if (!ctx) {\n'
              '        return;\n'
              '    }\n')
REVERB_NEW = """#include <cstdio>

namespace {
bool TunaSSReverbOn() {
    static const bool on = [] {
        const char* v = std::getenv("TUNA_SS_REVERB");
        const bool r = !(v && !std::strcmp(v, "0"));
        std::fprintf(stderr, "[ss-reverb] reverberacion=%s\\n", r ? "si" : "no");
        return r;
    }();
    return on;
}
} // namespace

extern "C" void AXFXReverbStdExpCallback_8012b830(CpuContext* ctx) {
    if (!ctx) {
        return;
    }
    if (!TunaSSReverbOn()) {  // tuna-skyward: TUNA_SS_REVERB=0, sin eco
        for (uint32_t channel = 0; channel < 3; ++channel) {
            try {
                if (uint8_t* p = ResolveGuestThreadRange(Memory::Read32(ctx->gpr[3] + channel * 4), 96 * 4))
                    std::memset(p, 0, 96 * 4);
            } catch (const Memory::AccessViolation&) {
            }
        }
        return;
    }
"""


def reverb_runtime(dst_rt):
    path = os.path.join(dst_rt, "src", "hle", "audio", "ax_effects.cpp")
    if not os.path.isfile(path):
        return "sin cambiar (no hay hle/audio/ax_effects.cpp)"
    code = _rd(path)
    if "TunaSSReverbOn" in code:
        return "ya estaba"
    work, missing = apply_edits(code, ((REVERB_OLD, REVERB_NEW),))
    if missing:
        return "**no aplicado**: ax_effects.cpp cambió (%s)" % missing
    _wr(path, work)
    return "TUNA_SS_REVERB=0 apaga la reverberación nativa"


# ------------------------------------------------------------------ freno --
# En Mario Kart el freno de Tuna está en VIWaitForRetrace: si el renderer
# lleva TUNA_SYNC_LAG cuadros sin tomar, el juego espera retraces. Skyward
# Sword no pasa por ahí (con el hilo GX el juego grababa 12.3 cuadros/s, el
# render dibujaba 10.2 y "esperas al renderer" seguía en 0): los cuadros que
# nadie dibuja gastan el hilo GX y la preparación, y le quitan CPU y memoria
# al render. TUNA_SS_FRENO=n frena en el fin de cuadro (VI_HLE_PresentFrame,
# después del GXCopyDisp): mientras el renderer tenga n cuadros sin tomar,
# espera hasta 3 retraces atendiendo alarmas y audio, como el ritmo normal.
FRENO_OLD = """            PaceToRetraceBoundary(paceDeadline);
            std::lock_guard<std::mutex> lock(g_viMutex);
            s_lastPacedRetraceCount = g_vi.retraceCount;
        }
    }
    if (presentedXfb) {
"""
FRENO_NEW = """            PaceToRetraceBoundary(paceDeadline);
            std::lock_guard<std::mutex> lock(g_viMutex);
            s_lastPacedRetraceCount = g_vi.retraceCount;
        }
    }
    // tuna-skyward: freno del juego al renderer (TUNA_SS_FRENO=n, 0 apagado).
    if (presentedXfb && paceToRetrace) {
        static const int freno = [] {
            const char* e = std::getenv("TUNA_SS_FRENO");
            const int n = e ? std::atoi(e) : 0;
            if (n > 0) std::fprintf(stderr, "[ss-freno] el juego espera si el renderer lleva %d cuadro(s) sin tomar\\n", n);
            return n < 0 ? 0 : n;
        }();
        for (int w = 0; freno > 0 && w < 3 && port_tuna_renderer_lag() >= freno; ++w) {
            if (w == 0) port_tuna_note_wait();
            Clock::time_point deadline{};
            {
                std::lock_guard<std::mutex> lock(g_viMutex);
                EnsureInitializedLocked();
                deadline = g_vi.lastRetrace + g_vi.retraceInterval;
            }
            PaceToRetraceBoundary(deadline);
            std::lock_guard<std::mutex> lock(g_viMutex);
            s_lastPacedRetraceCount = g_vi.retraceCount;
        }
    }
    if (presentedXfb) {
"""


def freno_vi(dst_rt):
    path = os.path.join(dst_rt, "src", "hle", "vi.cpp")
    if not os.path.isfile(path):
        return "sin cambiar (no hay hle/vi.cpp)"
    code = _rd(path)
    if "TUNA_SS_FRENO" in code:
        return "ya estaba"
    work, missing = apply_edits(code, ((FRENO_OLD, FRENO_NEW),))
    if missing:
        return "**no aplicado**: vi.cpp cambió (%s)" % missing
    _wr(path, "#include <cstdio>\n#include <cstdlib>\n" + work)
    return "TUNA_SS_FRENO en el fin de cuadro"


# ------------------------------------------------------- tiempo de GPU ----
# TUNA_SS_GPUTIEMPO=1 (ver ss_gputiempo.h): consultas de tiempo de GPU por
# etapa en Renderer::Impl::execute. Anclas sobre gl_renderer.cpp ya cambiado.
GPUTIEMPO_EDITS = (
    ('#include "ss_region.h"\n', '#include "ss_region.h"\n#include "ss_gputiempo.h"\n'),
    ('    const auto ssStart = port_host_time_ns();\n    const std::vector<Item>& items = cur->items;\n',
     '    const auto ssStart = port_host_time_ns();\n    ss_gputiempo::beginFrame();\n'
     '    const std::vector<Item>& items = cur->items;\n'),
    ('        const Item& it=ssInRow ? *ssRow.order[ssIndex-ssRow.begin] : items[ssIndex];\n',
     '        const Item& it=ssInRow ? *ssRow.order[ssIndex-ssRow.begin] : items[ssIndex];\n'
     '        if (it.type != IT_COPY) ss_gputiempo::phase(ss_gputiempo::Dibujos);\n'),
    ('                    const auto ssFmtStart = port_host_time_ns();\n',
     '                    const auto ssFmtStart = port_host_time_ns();\n'
     '                    ss_gputiempo::phase(ss_gputiempo::Formato);\n'),
    ('                    ss_render::profile.add(ss_render::Repack,ssFmtStart);\n',
     '                    ss_render::profile.add(ss_render::Repack,ssFmtStart);\n'
     '                    ss_gputiempo::phase(ss_gputiempo::Dibujos);\n'),
    ('            const auto ssCopyStart=port_host_time_ns();\n',
     '            const auto ssCopyStart=port_host_time_ns();\n'
     '            ss_gputiempo::phase(phase==ss_render::Display ? ss_gputiempo::Xfb :\n'
     '                                phase==ss_render::Depth ? ss_gputiempo::Z : ss_gputiempo::Color);\n'),
    ('    const auto ssElapsed = port_host_time_ns() - ssStart;\n',
     '    ss_gputiempo::endFrame();\n    const auto ssElapsed = port_host_time_ns() - ssStart;\n'),
)


def gputiempo(renderer_text):
    """gl_renderer.cpp con las consultas de tiempo de GPU. (texto, None) o (original, motivo)."""
    return apply_edits(renderer_text, GPUTIEMPO_EDITS)


# ------------------------------------------- confianza en listas de display --
# TUNA_SS_DLCONFIA=k (0 apagado). Cada llamada a una lista de display en caché
# compara la lista entera con la copia guardada (__memcmpeq, 11 % del hilo GX)
# y vuelve a calcular el hash de sus arreglos de vértices en cada época de
# sincronía (hashRange, 18 %; unas 6 épocas por cuadro). Con k:
#   * una lista ya comparada hace menos de k cuadros no se vuelve a comparar;
#   * los arreglos se rehacen una vez cada k cuadros, sin mirar las épocas.
# k=1 solo quita las repeticiones dentro del mismo cuadro. Si el juego
# reescribe una lista o un arreglo a mitad de cuadro en la misma dirección,
# se dibuja lo anterior hasta el cuadro siguiente (o k cuadros).
DLCONFIA_EDITS = (
    ('struct DlEntry {\n',
     """// tuna-skyward: TUNA_SS_DLCONFIA=k (ver tools/runtime/ss_perf.py).
static unsigned ssDlTrust() {
    static const unsigned value = [] {
        const char* e = getenv("TUNA_SS_DLCONFIA");
        const int n = e ? atoi(e) : 0;
        if (n > 0) port_log("[ss-dlconfia] listas y arreglos se verifican una vez cada %d cuadro(s)", n);
        return n > 0 ? unsigned(n) : 0u;
    }();
    return value;
}

struct DlEntry {
"""),
    ('    bool drawsOnly = false;  // no register loads between the draws: replayed without parsing\n};\n',
     """    bool drawsOnly = false;  // no register loads between the draws: replayed without parsing
    u64 ssChecked = ~0ull;  // tuna-skyward: cuadro de la última comparación completa
};

// tuna-skyward: compara la lista con la copia guardada, salvo que ya se haya
// comparado hace menos de TUNA_SS_DLCONFIA cuadros.
static bool ssDlSame(DlEntry& e, const u8* data, u32 size, u64 frame) {
    const unsigned k = ssDlTrust();
    if (k && e.ssChecked != ~0ull && frame - e.ssChecked < k) return true;
    if (memcmp(e.bytes.data(), data, size) != 0) return false;
    e.ssChecked = frame;
    return true;
}
"""),
    ('        u64 serial = perFlush ? gStreamSerial : (gSyncEpoch ^ (frameNumber << 40));\n',
     '        u64 serial = perFlush ? gStreamSerial\n'
     '                   : ssDlTrust() ? (frameNumber / ssDlTrust()) | (1ull << 63)  // tuna-skyward\n'
     '                                 : (gSyncEpoch ^ (frameNumber << 40));\n'),
    ('e.bytes.size() == size && memcmp(e.bytes.data(), data, size) == 0 && depsCurrent(e)) {',
     'e.bytes.size() == size && ssDlSame(e, data, size, frameNumber) && depsCurrent(e)) {'),
    ('        e.lastUsed = frameNumber;\n        e.drawsOnly = true;\n',
     '        e.lastUsed = frameNumber;\n        e.drawsOnly = true;\n        e.ssChecked = frameNumber;\n'),
)


def dlconfia(recorder_text):
    """gx_recorder.cpp con TUNA_SS_DLCONFIA. (texto, None) o (original, motivo)."""
    return apply_edits(recorder_text, DLCONFIA_EDITS)
