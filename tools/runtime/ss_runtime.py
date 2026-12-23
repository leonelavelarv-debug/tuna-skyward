#!/usr/bin/env python3
"""Fase 2: copia del runtime de WiiCompiled-tuna para Zelda Skyward Sword.

  ss_runtime.py --workspace /mnt/c/tuna-kart/third_party/wiicompiled-tuna \\
                --symbols config/SOUP01/symbols.txt --xref config/SOUP01/xref.json \\
                --mkw-symbols third_party/mkw/config/RMCP01/symbols.txt \\
                --slots /mnt/c/juegos/SOUP01/tuna/rel_slots.json [--juego SOUP01]

Hecho a partir de tools/galaxy2/sb4_runtime.py de Tuna (el port de Galaxy 2).
Crea <workspace>/runtime-skyward-<juego>/ (copia de runtime/; la de Mario
Kart no se toca) y en ella:

* cada sustitución nativa (PPC_NATIVE_OVERRIDE / REGISTER_NATIVE_*) con un
  único símbolo del mismo nombre en tu disco, o con par por bytes/llamadas
  (xref_gaddr.py), pasa a su dirección; las demás se apagan (TUNA_SS_OFF_*):
  el traductor deja entonces el código original del juego;
* cada MKW_GADDR(...) resuelto por nombre o por referencias (confianza alta o
  media) pasa a su dirección; MKW_GUEST_FUNC/NEXT y MKW_KNOWN_* también;
* los datos de arranque (kFacts) pasan a ser los de tu disco (mem1ArenaLo de
  OSInit, por referencias) y el punto de entrada a su __start;
* r13/r2 salen del RuntimeConfig.h de Skyward Sword, no del de Mario Kart;
* la región de 2 MiB que Mario Kart reserva en 0x81800000 para mods crece a
  12 MiB: es la ventana de los RELs pre-enlazados (rel_prelink.py);
* tuna_rel: OSLink/OSLinkFixed/OSUnlink nativos. El juego sigue cargando cada
  REL de rels.arc a su montículo como siempre, pero "enlazar" ya no reubica:
  restaura los datos iniciales del módulo en su sitio fijo, pone a cero su
  bss y escribe en el encabezado las direcciones fijas (secciones, prolog,
  epilog). El prolog que llama el juego es el traducido.
* tuna_ss: sustituciones propias de Skyward Sword (el video de Wii
  MotionPlus del arranque y OSExecl, que aquí no pueden correr) y el Wii
  Remote virtual con MotionPlus y Nunchuk (ss_input.py); las de WPAD/KPAD
  heredadas de Mario Kart en esas direcciones se apagan.
* PORT.md con todo lo hecho y lo que queda con direcciones de Mario Kart.
Y cambia projects/skyward-<juego>/recomp.yml para que el traductor use esa copia.

Que un nombre coincida no prueba que la función haga lo mismo: es el punto
de partida, no una garantía.
"""
import argparse
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hle_remap  # noqa: E402
import ss_input  # noqa: E402


def _rd(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _wr(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)

OFF_DEFS = ("// tuna skyward: sustituciones desactivadas (ver PORT.md de la copia del runtime)\n"
            "#define TUNA_SS_OFF_OVERRIDE(...)\n#define TUNA_SS_OFF_OVERRIDE_VOID(...)\n"
            "#define TUNA_SS_OFF_REGISTER(...)\n#define TUNA_SS_OFF_REGISTER_AS(...)\n"
            "#define TUNA_SS_OFF_TRANSLATED(...)\n")

GX = re.compile(r'(?P<m>MKW_GADDR(?:_CT)?)(?P<sp>\(\s*)(?P<addr>[0-9A-Fa-f]{8})(?P<end>\s*\))')

RX = re.compile(r'(?P<macro>PPC_NATIVE_OVERRIDE_VOID|PPC_NATIVE_OVERRIDE|REGISTER_NATIVE_FUNCTION_AS|'
                r'REGISTER_NATIVE_WRAPPER_AS|REGISTER_NATIVE_REPLACEMENT_AS|'
                r'REGISTER_NATIVE_FUNCTION|REGISTER_TRANSLATED_FUNCTION)(?P<sp>\s*\(\s*)(?P<ox>0x)?'
                r'(?P<addr>[0-9A-Fa-f]{8})(?P<rest>\s*,\s*(?P<name>\w+))')

OFF = {"PPC_NATIVE_OVERRIDE_VOID": "TUNA_SS_OFF_OVERRIDE_VOID", "PPC_NATIVE_OVERRIDE": "TUNA_SS_OFF_OVERRIDE",
       "REGISTER_NATIVE_FUNCTION_AS": "TUNA_SS_OFF_REGISTER_AS", "REGISTER_NATIVE_FUNCTION": "TUNA_SS_OFF_REGISTER",
       "REGISTER_NATIVE_WRAPPER_AS": "TUNA_SS_OFF_REGISTER_AS", "REGISTER_NATIVE_REPLACEMENT_AS": "TUNA_SS_OFF_REGISTER_AS",
       "REGISTER_TRANSLATED_FUNCTION": "TUNA_SS_OFF_TRANSLATED"}

FACTS_PAL = re.compile(r'\{"RMCP01", \'P\', 0x524D4350u, 1u, 0x[0-9A-Fa-f]+u, "EUR", "RVL-001\(EUR\)", "LEH", "PAL", "EU"\}')

GUEST_RX = re.compile(r'\b(MKW_GUEST_(?:FUNC|NEXT))\(\s*([0-9A-Fa-f]{8})\s*\)')

KNOWN_RX = re.compile(r'^([ \t]*)(MKW_KNOWN_\w+)\(\s*([0-9A-Fa-f]{8})(\s*,\s*)(\w+)', re.M)

IOS_ANCHOR = 'entries.push_back({0x80003144u, kIos36Date, "IOS36 date"});'

IOS_LINE = ('    // tuna skyward: versión de IOS que pide el disco (la deja el apploader). Los juegos con\n'
            '    // SDK nuevo (Galaxy 2, Skyward Sword) la comparan con la de 0x80003140 y si no coinciden muestran\n'
            '    // "Error #002". Aquí son la misma: no hay IOS de verdad.\n'
            '    entries.push_back({0x80003188u, kIos36Version, "Apploader IOS version (= 0x80003140)"});\n')

GX_MEM2_OLD = ("Memory::GetPointer(0x90000000u, 0x04000000u)", "tuna_gx_set_memory(mem1, 0x01800000u, mem2, 0x04000000u)")

GX_MEM2_NEW = ("Memory::GetPointer(0x90000000u, 0x08000000u)", "tuna_gx_set_memory(mem1, 0x01800000u, mem2, 0x08000000u)")

NAND_MOVE_OLD = """    if (PathExists(dstHost)) {
        return NAND_RESULT_EXISTS;
    }
"""

NAND_MOVE_NEW = """    // tuna skyward: rename reemplaza archivos del mismo volumen de forma atómica.
    // Nunca borrar el destino antes de saber si el movimiento puede terminar:
    // una falla de E/S o un movimiento entre volúmenes perdería la partida.
    // Los directorios existentes no se reemplazan (pueden contener partidas).
    if (PathExists(dstHost)) {
        if (IsDirectory(srcHost) || IsDirectory(dstHost)) return NAND_RESULT_EXISTS;
    }
"""

NAND_MOVE_UNSAFE = """    // tuna sb4: como IOS (y Dolphin), renombrar sobre algo del mismo tipo lo
    // reemplaza; solo archivo contra carpeta es inválido. Galaxy 2 vuelve a
    // crear /tmp/banner.bin en cada guardado y lo mueve encima del anterior.
    if (PathExists(dstHost)) {
        const bool srcIsDir = IsDirectory(srcHost);
        if (srcIsDir != IsDirectory(dstHost)) {
            return NAND_RESULT_INVALID;
        }
        std::error_code removeEc;
        if (srcIsDir) {
            std::filesystem::remove_all(dstHost, removeEc);
        } else {
            std::filesystem::remove(dstHost, removeEc);
        }
        if (removeEc) {
            return NAND_RESULT_UNKNOWN;
        }
    }
"""

ENTRY_RX = re.compile(r'(inline constexpr uint32_t kDefaultEntryAddress = )0x([0-9A-Fa-f]{8})u;')


def plan(regs, by_bytes=None):
    """(archivo, PAL) -> ('mover', addr_juego) | ('apagar', motivo)."""
    decision, used = {}, {}
    for r in regs:
        key = (r["file"], r["pal"])
        if key == ("hle/storage/nand_isfs.cpp", 0x801938FC):
            decision[key] = ("apagar", "hook interior IOS_Open+4 de MKW; el juego usa la entrada pública IOS_Open")
            continue
        b = (by_bytes or {}).get("%08X" % r["pal"])
        if r["clase"] in ("sin nombre", "varios") and b:
            r["clase"], r["destino"] = "único", [{"name": b["mkw"] + " (%s)" % b.get("por", "bytes"), "addr": "0x" + b["destino"]}]
        if r["clase"] != "único":
            decision[key] = ("apagar", r["clase"])
            continue
        addr = int(r["destino"][0]["addr"], 16)
        if addr in used and used[addr] != r["name"]:
            decision[key] = ("apagar", "misma dirección que %s" % used[addr])
            continue
        used[addr] = r["name"]
        decision[key] = ("mover", addr)
    return decision


def rewrite_file(path, rel, decision, log, gmap=None):
    with open(path, encoding="utf-8", errors="replace") as source:
        text = source.read()
    if "#define PPC_NATIVE_OVERRIDE" in text:
        return False
    changed = [False]

    def sub(m):
        pal = int(m.group("addr"), 16)
        d = decision.get((rel, pal))
        if d is None:
            return m.group(0)
        changed[0] = True
        if d[0] == "mover":
            log.append(("mover", rel, pal, d[1], m.group("name")))
            return "%s%s%s%08X%s" % (m.group("macro"), m.group("sp"), m.group("ox") or "", d[1], m.group("rest"))
        log.append(("apagar", rel, pal, d[1], m.group("name")))
        return "%s%s%s%s%s" % (OFF[m.group("macro")], m.group("sp"), m.group("ox") or "", m.group("addr"), m.group("rest"))

    new = RX.sub(sub, text)

    def gsub(m):
        target = (gmap or {}).get((rel, int(m.group("addr"), 16)))
        if target is None:
            return m.group(0)
        changed[0] = True
        log.append(("gaddr", rel, int(m.group("addr"), 16), target, m.group("m")))
        return "%s%s%08X%s" % (m.group("m"), m.group("sp"), target, m.group("end"))

    new = GX.sub(gsub, new)
    if changed[0]:
        if "TUNA_SS_OFF_" in new and "#define TUNA_SS_OFF_OVERRIDE" not in new:
            new = OFF_DEFS + new
        with open(path, "w", encoding="utf-8") as source:
            source.write(new)
    return changed[0]


def remap_guest_refs(root, moved, index, mkw, by_bytes):
    """Lo que el runtime llama por dirección de MKW sin registrar nada:
      * MKW_GUEST_FUNC/NEXT(pal): la traducción del juego en esa dirección;
      * MKW_KNOWN_*(pal, fn, ...): catálogo con el que lo traducido salta
        directo a una nativa (guest_abi/native_cpu_calls.inc).
    Con la dirección de MKW, en el juego apuntarían a otra función. Se llevan
    al juego (la sustitución movida, o el mismo símbolo, o el par por bytes); las
    entradas del catálogo sin dirección en el juego se quitan.
    [(archivo, macro, PAL, dirección en el juego o None, cómo)]."""
    by_pal = {pal: dst for _, _, pal, dst, _ in moved}
    by_name = {name: dst for _, _, _, dst, name in moved}
    exact = index.get("__exact__", {})
    out = []

    def resolve(pal):
        if pal in by_pal:
            return by_pal[pal], "sustitución movida"
        hit = mkw.at(pal, exact=True) if mkw else None
        if hit and len(exact.get(hit[0], [])) == 1:
            return exact[hit[0]][0][1], "símbolo %s" % hit[0]
        # El decomp de MKW antepone el archivo a algunos estáticos
        # (OS_Alarm_InsertAlarm); vale el nombre corto si mide lo mismo.
        name = hit[0] if hit else ""
        while "_" in name.strip("_"):
            name = name.split("_", 1)[1] if not name.startswith("_") else ""
            hits = exact.get(name, [])
            if name and len(hits) == 1 and hit[2] and hits[0][2] == hit[2]:
                return hits[0][1], "símbolo %s = %s (mismo tamaño)" % (hit[0], name)
        b = (by_bytes or {}).get("%08X" % pal)
        if b:
            return int(b["destino"], 16), "par por %s (%s)" % (b.get("por", "bytes"), b.get("mkw", ""))
        return None, (hit[0] if hit else "sin símbolo MKW")

    walks = [(d, p) for d in (root, os.path.join(os.path.dirname(root), "include"))
             for p in os.walk(d)]
    for base, (dp, _, fns) in walks:
        for fn in fns:
            if not fn.endswith((".cpp", ".cc", ".h", ".inc")):
                continue
            path = os.path.join(dp, fn)
            rel = os.path.relpath(path, os.path.dirname(root)).replace("\\", "/")
            text = _rd(path)
            if "#define MKW_GUEST_FUNC" in text:
                continue

            def gsub(m):
                pal = int(m.group(2), 16)
                dst, how = resolve(pal)
                out.append((rel, m.group(1), pal, dst, how))
                return m.group(0) if dst is None else "%s(%08X)" % (m.group(1), dst)

            def ksub(m):
                if m.group(2).startswith("MKW_KNOWN") and m.string[max(0, m.start() - 8):m.start()].endswith("define "):
                    return m.group(0)
                pal, name = int(m.group(3), 16), m.group(5)
                dst = by_name.get(name, by_pal.get(pal))
                out.append((rel, m.group(2), pal, dst, name))
                if dst is None:
                    return "%s// tuna skyward: sin dirección en el juego, quitado: %s(%08X%s%s" % (
                        m.group(1), m.group(2), pal, m.group(4), name)
                return "%s%s(%08X%s%s" % (m.group(1), m.group(2), dst, m.group(4), name)

            new = GUEST_RX.sub(gsub, text)
            new = KNOWN_RX.sub(ksub, new)
            if new != text:
                _wr(path, new)
    return out


def patch_ios(dst_rt):
    path = os.path.join(dst_rt, "src", "system_bridge.cpp")
    if not os.path.isfile(path):
        return "sin cambiar (no hay src/system_bridge.cpp)"
    text = _rd(path)
    if "0x80003188u" in text:
        return "ya estaba"
    if text.count(IOS_ANCHOR) != 1:
        return "NO aplicado: system_bridge.cpp cambió"
    _wr(path, text.replace(IOS_ANCHOR, IOS_ANCHOR + "\n" + IOS_LINE.rstrip("\n")))
    return "0x80003188 = versión de 0x80003140"


def patch_gx_mem2(dst_rt):
    """El runtime da al juego 128 MiB de MEM2 (0x80003118) pero Tuna GX solo ve 64.

    Mario Kart no pasa de los 64 MiB bajos; Galaxy 2 ponía texturas y datos de vértices
    arriba (0x97040B00 en el primer arranque) y Tuna los leía como ceros
    ("gx: dirección física 17040b00 fuera de MEM1/MEM2").
    """
    path = os.path.join(dst_rt, "src", "hle", "gx_tuna", "gx_tuna.cpp")
    if not os.path.isfile(path):
        return "sin cambiar (no hay hle/gx_tuna/gx_tuna.cpp)"
    text = _rd(path)
    if all(n in text for n in GX_MEM2_NEW):
        return "ya estaba"
    if any(text.count(o) != 1 for o in GX_MEM2_OLD):
        raise ValueError("gx_tuna.cpp cambió: no se verificó el acceso a los 128 MiB de MEM2")
    for o, n in zip(GX_MEM2_OLD, GX_MEM2_NEW):
        text = text.replace(o, n)
    _wr(path, text)
    return "Tuna GX ve los 128 MiB de MEM2"


# Tuna GX trata el alfa del EFB como si siempre existiera. En la Wii, con el formato
# GX_PF_RGB8_Z24 el EFB no tiene alfa: las copias y la mezcla con el alfa de destino
# lo leen como 1. El DOF de Skyward Sword (EGG::DrawPathDOF) dibuja y copia en RGB8:
# en Tuna esas copias salían con alfa 0, la escena nítida se mezclaba con alfa 0 al
# final y en pantalla quedaba negro con un recuadro claro (el rincón de trabajo del
# EFB en 336,224). El arreglo va en una copia propia de tuna_gx dentro del runtime
# del juego: el tuna_gx de Tuna Kart no se toca.
GX_ALPHA_EDITS = (
    ("    std::unordered_map<u64, CopyTex> copies;",
     "    ss_efb::Pool ssPool;\n    std::unordered_map<u64, CopyTex> copies;", "reserva de copias"),
    ("""        glDeleteTextures(1, &c.tex);
        glDeleteFramebuffers(1, &c.fbo);
        c.tex = c.fbo = 0;
    }
    if (!c.tex) {
        glGenTextures(1, &c.tex);""",
     """        if (key != kXfbCopyKey) {
            ssPool.resize(c, w, h, cur->number, format);
        } else {
            glDeleteTextures(1, &c.tex);
            glDeleteFramebuffers(1, &c.fbo);
            c = {};
        }
    }
    if (!c.tex) {
        ++ss_efb::stats.created;
        glGenTextures(1, &c.tex);""", "reutilizar destinos de igual tamaño"),
    ("void Renderer::Impl::evictCopies() {",
     "void Renderer::Impl::evictCopies() {\n    ssPool.trim(cur->number);", "caducar reserva"),
    ("    const std::vector<Item>& items = cur->items;",
     "    const auto ssStart = port_host_time_ns();\n    const std::vector<Item>& items = cur->items;", "inicio del render"),
    ("""        glInvalidateFramebuffer(GL_FRAMEBUFFER, 2, depthOnly);
    }
}""",
     """        glInvalidateFramebuffer(GL_FRAMEBUFFER, 2, depthOnly);
    }
    const auto ssElapsed = port_host_time_ns() - ssStart;
    if (ssRecords) {
        ++ss_record::window.frames;
        ss_record::window.renderNs+=ssElapsed;
    }
    if (ss_postfx::test.mode) {
        auto& totals=ss_postfx::test.counts;
        ++totals.frames;
        totals.render+=ssElapsed;
        totals.draws+=ss_render::profile.draws-ssFirstDraw;
    }
    if (ss_pack24::trial.mode) {
        auto& c=ss_pack24::trial.counts;
        ++c.frames;
        c.render+=ssElapsed;
        c.batches+=ss_render::profile.draws-ssFirstDraw;
        c.indices+=this->cur->indices.size();
    }
    if (regionTest.mode) {
        auto& c=regionTest.counts;
        ++c.frames;
        c.render+=ssElapsed;
        c.batches+=ss_render::profile.draws-ssFirstDraw;
        c.indices+=this->cur->indices.size();
    }
    ss_vbo::trial.note(this->cur->ssVbo,ssElapsed,ss_render::profile.draws-ssFirstDraw,
                       this->cur->indices.size());
    if (ss_z2::trial.mode) {
        auto& stats=ss_z2::trial.counts;
        ++stats.frames;
        if (ssMenu.twoDepth) {
            ++stats.matched;
            stats.groups+=ss_menu::rowStats.groups-ssFirstGroup;
            stats.renderNs+=ssElapsed;
            stats.draws+=ss_render::profile.draws-ssFirstDraw;
        }
    }
    if (ss_mrt::trial.mode) {
        auto& m=ss_mrt::trial.counts;
        ++m.frames;
        m.eligible+=unsigned(ssTiles.eligible);
        m.ns+=ssElapsed;
        m.batches+=ss_render::profile.draws-ssFirstDraw;
        m.indices+=this->cur->indices.size();
    }
    ssMenu.finish();
    ss_menu::rowStats.finish();
    ss_copies::stats.finish();
    ss_efb::stats.finish(ssElapsed, ssPool.bytes);
    ss_render::profile.finish(ssElapsed, this->cur->indices.size(), this->cur->ssSmall);
}""", "medición del render"),
    ("static const char* kCopyFs = R\"(#version 320 es\n",
     "static GLint sTunaSSAlphaOneLoc = -1;  // tuna-skyward: EFB sin alfa\n"
     "static const char* kCopyFs = R\"(#version 320 es\n", "declaración"),
    ("uniform int u_mode;\nin vec2 v_uv;",
     "uniform int u_mode;\nuniform int u_alpha_one;  // tuna-skyward: EFB en RGB8_Z24, el alfa se lee como 1\n"
     "in vec2 v_uv;", "uniform del shader de copias"),
    # Z24 del EFB: extraer los tres bytes antes de seleccionar el canal de destino.
    # El sampler de baja precisión y fract(z * 65536) perdían los bits bajos.
    ("layout(binding = 1) uniform sampler2D s_depth;",
     "layout(binding = 1) uniform highp sampler2D s_depth;\n"
     "uniform int u_depth_copy;\nuniform int u_ss_pair;", "precisión de profundidad"),
    ("    vec4 c = texture(s_color, v_uv);\n",
     """    vec4 c;
    if (u_depth_copy != 0) {
        highp uint z = uint(round(clamp(texture(s_depth, v_uv).r, 0.0, 1.0) * 16777215.0));
        c = vec4(float(z >> 16), float((z >> 8) & 255u), float(z & 255u), 255.0) / 255.0;
    } else {
        c = texture(s_color, v_uv);
        if (u_alpha_one != 0) c.a = 1.0;
    }
""", "alfa y profundidad de las copias"),
    ("""    else {                                               // Z copies
        float z = texture(s_depth, v_uv).r;
        o = vec4(z, fract(z * 256.0), fract(z * 65536.0), z);
    }
""", "    else o = c;\n    if (u_ss_pair != 0) o.g = o.a;\n", "quitar la aproximación Z"),
    ("""        if (zcopy) {
            mode = 11;
        } else {
            switch (fmt) {""",
     """        {
            if (zcopy) intensity = false;
            switch (fmt) {""", "selección de canal Z"),
    ("    copyModeLoc = glGetUniformLocation(copyProgram, \"u_mode\");\n",
     "    copyModeLoc = glGetUniformLocation(copyProgram, \"u_mode\");\n"
     "    ssPairLoc = glGetUniformLocation(copyProgram, \"u_ss_pair\");\n"
     "    copyDepthLoc = glGetUniformLocation(copyProgram, \"u_depth_copy\");\n"
     "    sTunaSSAlphaOneLoc = glGetUniformLocation(copyProgram, \"u_alpha_one\");\n", "ubicación del uniform"),
    ("        glUniform1i(copyModeLoc, mode);\n",
     "        glUniform1i(copyModeLoc, mode);\n"
     "        glUniform1i(ssPairLoc, dst.format==GL_RG8);\n"
     "        if (!ssGrouped) glUniform1i(copyDepthLoc, zcopy ? 1 : 0);\n"
     "        if (!ssGrouped) glUniform1i(sTunaSSAlphaOneLoc, (!zcopy && (it.copyPixFmt & 7) != 1) ? 1 : 0);  // tuna-skyward\n",
     "formato del EFB al copiar"),
    ("                it.dstRGB = dstF[(cm >> 5) & 7];\n                it.eq = GL_FUNC_ADD;\n            }\n",
     "                it.dstRGB = dstF[(cm >> 5) & 7];\n                it.eq = GL_FUNC_ADD;\n            }\n"
     "            if ((bp[0x43] & 7) != 1) {  // tuna-skyward: sin alfa en el EFB, el alfa de destino vale 1\n"
     "                auto one = [](GLenum f) {\n"
     "                    return f == GL_DST_ALPHA ? (GLenum)GL_ONE : f == GL_ONE_MINUS_DST_ALPHA ? (GLenum)GL_ZERO : f;\n"
     "                };\n"
     "                it.srcRGB = one(it.srcRGB);\n"
     "                it.dstRGB = one(it.dstRGB);\n"
     "            }\n", "mezcla con el alfa de destino"),
    # Diagnóstico (F12): el formato del EFB en cada lote y en cada copia, y una línea
    # al arrancar que confirma que esta copia de tuna_gx es la que se compiló.
    ("            it.dstAlpha = (bp[0x42] >> 8) & 1;\n",
     "            it.copyCmode = cm;  // GXCopyTex puede apagar la lógica antes de la copia.\n"
     "            it.copyPixFmt = bp[0x43];  // tuna-skyward: formato del EFB del lote (para el registro)\n"
     "            it.dstAlpha = (bp[0x42] >> 8) & 1;\n", "formato del lote"),
    ("cmode %06x zmode %06x\", cp[1] & 0x3FF,", "cmode %06x zmode %06x pf %u\", cp[1] & 0x3FF,", "registro de copias"),
    ("it.copyCmode, it.copyZmode);", "it.copyCmode, it.copyZmode, it.copyPixFmt & 7);", "registro de copias (valor)"),
    ("\"%.0fx%.0f tex0 %08x tex1 %08x screen texgens %x\",",
     "\"%.0fx%.0f tex0 %08x tex1 %08x screen texgens %x pf %u cmode %06x or8 %u ztex %x fog %x\",", "registro de lotes"),
    ("p.uids[it.uid].screenTexGens);", "p.uids[it.uid].screenTexGens, it.copyPixFmt & 7, it.copyCmode, p.uids[it.uid].logicOr8, p.uids[it.uid].zTex, p.uids[it.uid].fogSel);", "registro de lotes (valor)"),
    ("    sTunaSSAlphaOneLoc = glGetUniformLocation(copyProgram, \"u_alpha_one\");\n",
     "    sTunaSSAlphaOneLoc = glGetUniformLocation(copyProgram, \"u_alpha_one\");\n"
     "    port_log(\"tuna-skyward: EFB sin alfa (RGB8_Z24) = alfa 1 en copias y mezcla (uniform %d)\", (int)sTunaSSAlphaOneLoc);\n",
     "línea de arranque"),
    # Al conservar el EFB un cuadro puede empezar leyendo la Z del anterior.
    ("    // Tuna: el EFB conserva su contenido entre cuadros, como en la consola\n",
     "    bool preserveEfbDepth = false;\n"
     "    // Tuna: el EFB conserva su contenido entre cuadros, como en la consola\n", "estado de conservación"),
    ("        if (!keepEfb || initedFbo != efb.fbo) {\n",
     "        preserveEfbDepth = keepEfb != 0;\n"
     "        if (!keepEfb || initedFbo != efb.fbo) {\n"
     "            sTunaSSEfbPf = -1;  // el EFB nuevo no hereda formato\n", "reinicio del formato"),
    ("    glBindFramebuffer(GL_FRAMEBUFFER, efb.fbo);\n    glInvalidateFramebuffer(GL_FRAMEBUFFER, 2, depthOnly);\n",
     "    glBindFramebuffer(GL_FRAMEBUFFER, efb.fbo);\n"
     "    // tuna-skyward: con KEEP_EFB solo se descarta el stencil.\n"
     "    if (preserveEfbDepth) glInvalidateFramebuffer(GL_FRAMEBUFFER, 1, depthOnly + 1);\n"
     "    else glInvalidateFramebuffer(GL_FRAMEBUFFER, 2, depthOnly);\n", "conservar profundidad entre cuadros"),
    # Reinterpretación del EFB al cambiar de formato (como la Wii y Dolphin): con RGB8_Z24
    # los 24 bits son R8 G8 B8; con RGBA6_Z24 los mismos bits se leen como R6 G6 B6 A6.
    # El DOF de Skyward Sword dibuja en RGB8 y cambia a RGBA6 para sacar la máscara del
    # alfa (los 6 bits bajos del azul); sin esto, la escena final salía en un recuadro.
    ("static const char* kCopyFs = R\"(#version 320 es\n",
     "static const char* kTunaSSReinterpretFs = R\"(#version 320 es\n"
     "precision highp float;\n"
     "precision highp int;  // 24 bits por píxel: mediump (16 bits en la Mali) no alcanza\n"
     """uniform int u_to6;
#ifdef SS_EXT
layout(location=0) inout highp vec4 o;
#else
layout(location=0) out highp vec4 o;
#ifndef SS_ARM
uniform highp sampler2D s_src;
#endif
#endif
void main() {
#ifdef SS_EXT
    vec4 c = o;
#elif defined(SS_ARM)
    vec4 c = gl_LastFragColorARM;
#else
    vec4 c = texelFetch(s_src, ivec2(gl_FragCoord.xy), 0);
#endif
"""
     """#ifdef SS_PACK24
    // packUnorm4x8 pone el primer canal en los ocho bits bajos.
    // Conservar los seis bits altos de cada byte y replicar los dos de arriba.
    if (u_to6 != 0) {
        uint rgb = packUnorm4x8(c.bgra);
        uint q = ((rgb >> 16) & 0xfcu) | ((rgb >> 2) & 0xfc00u) |
                 ((rgb << 12) & 0xfc0000u) | (rgb << 26);
        o = unpackUnorm4x8(q | ((q >> 6) & 0x03030303u));
    } else {
        uint q = packUnorm4x8(c);
        uint rgb = ((q & 0xfcu) << 16) | ((q & 0xfc00u) << 2) |
                   ((q & 0xfc0000u) >> 12) | (q >> 26);
        o = unpackUnorm4x8(rgb | 0xff000000u).bgra;
    }
#else
"""
     "    if (u_to6 != 0) {\n"
     "        uvec3 b = uvec3(round(clamp(c.rgb, 0.0, 1.0) * 255.0));\n"
     "        uint v = (b.r << 16) | (b.g << 8) | b.b;\n"
     "        uvec4 s = uvec4(v >> 18, (v >> 12) & 63u, (v >> 6) & 63u, v & 63u);\n"
     "        o = vec4((s << 2) | (s >> 4)) / 255.0;\n"
     "    } else {\n"
     "        uvec4 s = uvec4(round(clamp(c, 0.0, 1.0) * 255.0)) >> 2;\n"
     "        uint v = (s.r << 18) | (s.g << 12) | (s.b << 6) | s.a;\n"
     "        o = vec4(float(v >> 16), float((v >> 8) & 255u), float(v & 255u), 255.0) / 255.0;\n"
     "    }\n"
     "#endif\n"
     "}\n"
     ")\";\n"
     "static GLuint sTunaSSReinterpretProg = 0, sTunaSSReinterpretTex = 0, sTunaSSReinterpretFbo = 0;\n"
     "static GLint sTunaSSReinterpretTo6 = -1;\n"
     "static int sTunaSSReinterpretW = 0, sTunaSSReinterpretH = 0, sTunaSSEfbPf = -1;\n"
     "static unsigned sTunaSSReinterprets = 0;\n"
     "static const char* kCopyFs = R\"(#version 320 es\n", "shader de reinterpretación"),
    ("    copyRectLoc = glGetUniformLocation(copyProgram, \"u_rect\");\n",
     "    copyRectLoc = glGetUniformLocation(copyProgram, \"u_rect\");\n"
     "    {  // tuna-skyward: reinterpretación RGB8 <-> RGBA6 del EFB\n"
     "        GLuint rvs = compileShader(GL_VERTEX_SHADER, kCopyVs), rfs = compileShader(GL_FRAGMENT_SHADER, kTunaSSReinterpretFs);\n"
     "        if (rvs && rfs) sTunaSSReinterpretProg = linkProgram(rvs, rfs);\n"
     "        if (rvs) glDeleteShader(rvs);\n"
     "        if (rfs) glDeleteShader(rfs);\n"
     "        if (sTunaSSReinterpretProg) sTunaSSReinterpretTo6 = glGetUniformLocation(sTunaSSReinterpretProg, \"u_to6\");\n"
     "        port_log(\"tuna-skyward: reinterpretación del EFB RGB8 <-> RGBA6 %s\", sTunaSSReinterpretProg ? \"lista\" : \"NO disponible\");\n"
     "    }\n", "programa de reinterpretación"),
    ("    glGenVertexArrays(1, &copyVao);",
     """    glGenVertexArrays(1, &copyVao);
    if (sTunaSSReinterpretProg)
        ss_efb::fetch.init(copyVao,kCopyVs,kTunaSSReinterpretFs,compileShader,linkProgram);
    ss_efb::initPack(copyVao,kCopyVs,kTunaSSReinterpretFs,compileShader,linkProgram);
    ss_mrt::trial={};
    if (const unsigned mode=ss_mrt::requested()) {
        if (ssMrt.init(copyVao,kCopyVs,compileShader,linkProgram)) ss_mrt::trial.mode=mode;
    }
    if (getenv("TUNA_SS_MRT"))
        port_log("[ss-mrt-inicio] modo=%u prueba=%u",ss_mrt::trial.mode,unsigned(ssMrt.program!=0));""",
     "comprobar lectura del framebuffer al arrancar"),
    ("void Renderer::Impl::dumpTarget(GLuint fbo, int w, int h, const char* name, bool flip) {\n",
     "// tuna-skyward: el EFB cambia de RGB8_Z24 a RGBA6_Z24 (o al revés): los mismos 24 bits\n"
     "// se leen de otra forma. El shader de arriba lee el color anterior y escribe el nuevo.\n"
     "static void TunaSSPrepareScratch(EfbTarget& t) {\n"
     "    glActiveTexture(GL_TEXTURE0);\n"
     "    if (sTunaSSReinterpretW != t.width || sTunaSSReinterpretH != t.height) {\n"
     "        if (sTunaSSReinterpretTex) {\n"
     "            glDeleteTextures(1, &sTunaSSReinterpretTex);\n"
     "            glDeleteFramebuffers(1, &sTunaSSReinterpretFbo);\n"
     "        }\n"
     "        glGenTextures(1, &sTunaSSReinterpretTex);\n"
     "        glBindTexture(GL_TEXTURE_2D, sTunaSSReinterpretTex);\n"
     "        glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, t.width, t.height);\n"
     """        // Igual que createTarget: los efectos a media escala filtran el color.
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        if (!(ss_efb::mode() & 1)) {
            glGenFramebuffers(1, &sTunaSSReinterpretFbo);
            glBindFramebuffer(GL_FRAMEBUFFER, sTunaSSReinterpretFbo);
            glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, sTunaSSReinterpretTex, 0);
        }
"""
     "        sTunaSSReinterpretW = t.width;\n"
     "        sTunaSSReinterpretH = t.height;\n"
     "    }\n"
     "}\n\n"
     "static void TunaSSReinterpretEfb(EfbTarget& t, GLuint vao, bool to6, bool flat=true, const ss_region::Box* region=nullptr) {\n"
     "    if (!sTunaSSReinterpretProg) return;\n"
     "    const bool direct=ss_efb::fetch.select(flat);\n"
     "    if (!direct) TunaSSPrepareScratch(t);\n"
     "    glDisable(GL_SCISSOR_TEST);\n"
     """    if (direct) {
        // El fragmento lee su propio píxel. Mantener intacto el destino.
        glBindFramebuffer(GL_FRAMEBUFFER,t.fbo);
    } else if (ss_efb::mode() & 1) {
        // El nombre del FBO identifica el EFB entre cuadros. Solo cambia el color,
        // sin tocar profundidad ni stencil. El shader cubre todo el nuevo destino.
        glBindFramebuffer(GL_FRAMEBUFFER, t.fbo);
        std::swap(t.color, sTunaSSReinterpretTex);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, t.color, 0);
        const GLenum attachment = GL_COLOR_ATTACHMENT0;
        glInvalidateFramebuffer(GL_FRAMEBUFFER, 1, &attachment);
        ++ss_efb::stats.swaps;
    } else {
        glBindFramebuffer(GL_READ_FRAMEBUFFER, t.fbo);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, sTunaSSReinterpretFbo);
        glBlitFramebuffer(0, 0, t.width, t.height, 0, 0, t.width, t.height, GL_COLOR_BUFFER_BIT, GL_NEAREST);
        glBindFramebuffer(GL_FRAMEBUFFER, t.fbo);
    }
"""
     "    glViewport(0, 0, t.width, t.height);\n"
     "    glDisable(GL_BLEND);\n"
     "    glDisable(GL_DEPTH_TEST);\n"
     "    glDisable(GL_CULL_FACE);\n"
     "    const GLboolean stencil = glIsEnabled(GL_STENCIL_TEST);\n"
     "    glDisable(GL_STENCIL_TEST);\n"
     "    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);\n"
     """    if (direct) {
        auto& test=ss_pack24::trial;
        const bool packed=test.active() && ss_efb::packedFetch.program;
        if (test.mode) {
            if (to6) ++test.counts.to6;
            else ++test.counts.from6;
            test.counts.packed+=packed;
        }
        const auto& shader=packed ? ss_efb::packedFetch : ss_efb::fetch;
        glUseProgram(shader.program);
        glUniform1i(shader.to6,to6 ? 1 : 0);
    } else {
        glUseProgram(sTunaSSReinterpretProg);
        glUniform1i(sTunaSSReinterpretTo6,to6 ? 1 : 0);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D,sTunaSSReinterpretTex);
        glBindSampler(0,0);
    }
"""
     """    const bool clip=direct && region && region->valid();
    if (clip) {
        glEnable(GL_SCISSOR_TEST);
        glScissor(region->left,t.height-region->bottom,region->width(),region->height());
    }
    glBindVertexArray(vao);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
    if (clip) {
        glDisable(GL_SCISSOR_TEST);
        if (!to6) {
            // El ciclo conserva los 24 bits RGB fuera de la región. La
            // conversión completa también deja el alfa físico en 255.
            constexpr GLfloat white[4]={1,1,1,1};
            glColorMask(GL_FALSE,GL_FALSE,GL_FALSE,GL_TRUE);
            glClearBufferfv(GL_COLOR,0,white);
            glColorMask(GL_TRUE,GL_TRUE,GL_TRUE,GL_TRUE);
        }
    }
"""
     "    if (stencil) glEnable(GL_STENCIL_TEST);\n"
     "    if (sTunaSSReinterprets++ < 4) port_log(\"tuna-skyward: EFB reinterpretado a %s\", to6 ? \"RGBA6\" : \"RGB8\");\n"
     "}\n\n"
     "void Renderer::Impl::dumpTarget(GLuint fbo, int w, int h, const char* name, bool flip) {\n",
     "función de reinterpretación"),
    ("        bool toHudTarget = inHudSection && hudMode == HudMode::Target;\n        if (it.type == IT_COPY) {\n",
     "        bool toHudTarget = inHudSection && hudMode == HudMode::Target;\n"
     "        if (cur == &efb && !toHudTarget && (it.type == IT_COPY || (it.program && it.idxCount))) {\n"
     "            const int pf = (int)(it.copyPixFmt & 7);  // tuna-skyward: formato del EFB de este paso\n"
     "            if (pf <= 1) {\n"
     "                if (sTunaSSEfbPf >= 0 && sTunaSSEfbPf <= 1 && pf != sTunaSSEfbPf) {\n"
     "                    const auto ssFmtStart = port_host_time_ns();\n"
     """                    if (regionTest.mode) ++regionTest.counts.changes;
                    if (pf==1 && ssCanClip && !ssInRow) {
                        auto bounds=ss_region::bounds(items,ssIndex,IT_DRAW,IT_COPY,GL_TRIANGLES);
                        if (bounds.valid()) {
                            ++regionTest.counts.pairs;
                            if (regionTest.active()) {
                                ssRegion=bounds;
                                ++regionTest.counts.clipped;
                                regionTest.counts.saved+=2u*(640*528-bounds.width()*bounds.height());
                            }
                        }
                    }
                    TunaSSReinterpretEfb(efb,copyVao,pf==1,ssFlat && !gTunaDebugView,
                                         ssRegion.valid() ? &ssRegion : nullptr);
                    if (!pf) ssRegion={};
"""
     "                    ss_render::profile.add(ss_render::Repack,ssFmtStart);\n"
     "                    glBindFramebuffer(GL_FRAMEBUFFER, cur->fbo);\n"
     "                    lastProgram = ~0u;\n"
     "                    lastVao = ~0u;\n"
     "                    gs.forget();\n"
     "                }\n"
     "                sTunaSSEfbPf = pf;\n"
     "            }\n"
     "        }\n"
     "        if (it.type == IT_COPY) {\n", "cambio de formato en el bucle de dibujo"),
    # La operación lógica forma parte del programa. Cada dibujo necesita ver
    # el destino que dejó el anterior, incluso si ambos usan el mismo estado.
    ("            bp[reg] = v & 0xFFFFFF;\n", """            if (reg == 0x41 && (bp[0x43] & 7) == 0 &&
                ((bp[reg] & 0xF80Bu) == 0x700Au) != ((v & 0xF80Bu) == 0x700Au)) uidDirty = true;
            bp[reg] = v & 0xFFFFFF;
""", "clave BP de OR"),
    ("lastDrawReusable = !uidDirty;", "lastDrawReusable = !uidDirty && !uid.logicOr8;", "separar OR consecutivos"),
    ("if (!b || b->endWord != first || !sameBatchState(*b, it))",
     "if (uid.logicOr8 || !b || b->endWord != first || !sameBatchState(*b, it))", "no agrupar OR"),
    ("        EfbTarget& t = *cur;\n", """        EfbTarget& t = *cur;
        const ShaderUid& ssUid = this->cur->uids[it.uid];
        if (dumpingCopies && (it.copyPixFmt & 7) == 0 && (it.texMask & 1) &&
            it.tex[0] != ~0u && (it.tex[0] & 0x80000000u)) {
            port_log("SS RGB8 tras copia %d: cmode %06x or8 %u ztex %x fog %x",
                     copyDumpSeq, it.copyCmode, ssUid.logicOr8, ssUid.zTex, ssUid.fogSel);
        }
        if (ssUid.logicOr8) {
            const auto ssLogicStart=port_host_time_ns();
            // La unidad 12 queda fuera de GX (0..7) y de los datos del VS (8..11).
            // Reusar el temporal de reinterpretación evita otra textura de pantalla.
            TunaSSPrepareScratch(t);
            glBindFramebuffer(GL_FRAMEBUFFER, t.fbo);
            glActiveTexture(GL_TEXTURE12);
            glBindTexture(GL_TEXTURE_2D, sTunaSSReinterpretTex);
            glBindSampler(12, 0);
            ss_render::Rect area{0,0,t.width,t.height};
            if ((ss_render::flags() & 2) && !eye && !dumpingCopies) {
                area=ss_render::clipped(it.sc,t.width,t.height,float(t.width)/kEfbW,float(t.height)/kEfbH);
                ss_render::profile.saved+=uint64_t(t.width*t.height-area.w*area.h)*4;
            }
            if (area.w && area.h)
                glCopyTexSubImage2D(GL_TEXTURE_2D,0,area.x,area.y,area.x,area.y,area.w,area.h);
            ss_render::profile.add(ss_render::Logic,ssLogicStart);
            gs.forget();
        }
""", "destino RGB8 antes del OR"),
    ("                pendingUids.push_back(it.uid);\n", """                pendingUids.push_back(it.uid);
                // La restauración y la composición finales van al XFB. Si faltan
                // sus programas se presenta el área de trabajo del desenfoque.
                if (!it.depthTest && it.idxCount == 6 && (it.texMask & 1) &&
                    it.tex[0] != ~0u && (it.tex[0] & 0x80000000u)) syncUid[it.uid] = 1;
""", "preparar la composición antes de presentar"),
)

# RGB8 se usa como 24 bits empaquetados. El OR combina los bits de la
# máscara con el color previo, incluso cuando la salida del TEV es negra.
GX_SHADER_EDITS = {
    "gl_shadergen.h": (
        ("    uint32_t efbHasAlpha;\n", "    uint32_t efbHasAlpha;\n    uint32_t logicOr8;\n", "clave OR RGB8"),
    ),
    "gl_shadergen.cpp": (
        ('#include "gl_shadergen.h"', '#include "gl_shadergen.h"\n#include "ss_record.h"', "registro de lote"),
        (r'    o.w("  uint rb = vtxRec[u_firstOrdinal + uint(gl_VertexID)] * %uu;\n", (unsigned)kRecWords);',
         r"""    if (gVsDataTextures && ss_record::mode()) {
        o.w("  uint ssRecord;\n");
        o.w("  if ((u_firstOrdinal & 0x80000000u) != 0u) ssRecord = u_firstOrdinal & 0x7fffffffu;\n");
        o.w("  else ssRecord = vtxRec[u_firstOrdinal + uint(gl_VertexID)];\n");
        o.w("  uint rb = ssRecord * %uu;\n", (unsigned)kRecWords);
    } else {
        o.w("  uint rb = vtxRec[u_firstOrdinal + uint(gl_VertexID)] * %uu;\n", (unsigned)kRecWords);
    }""", "índice de registro por uniforme"),
        ("    u.efbHasAlpha = pixFmt == 1;", """    // BP 41: lógica activa, sin blend ni resta, GX_LO_OR y escritura de RGB.
    u.logicOr8 = pixFmt == 0 && (bp[0x41] & 0xF80Bu) == 0x700Au;
    u.efbHasAlpha = pixFmt == 1;""", "modo OR RGB8"),
        (r'    o.w("flat in uint v_pix;\n");',
         r"""    if (u.logicOr8) o.w("layout(binding = 12) uniform highp sampler2D ss_dst;\n");
    o.w("flat in uint v_pix;\n");""", "textura OR"),
        (r'        o.w("  {\n    float zc = floor(clamp(v_gxz, 0.0, 1.0) * 16777215.0);\n");',
         r"""        if (u.zTex)
            o.w("  {\n    float zc = round(gl_FragDepth * 16777215.0);\n");
        else {
            // v_gxz ya incluye la división por W. Interpolarlo con perspectiva
            // vuelve a ponderar por 1/W y puede blanquear el suelo
            // cuando un vértice queda detrás de la cámara. Solo en VR la
            // cámara de la niebla difiere de la que rasteriza el triángulo.
            o.w("  {\n    highp float zFog = vrFlags.x == 1 ? v_gxz : gl_FragCoord.z;\n");
            o.w("    float zc = floor(clamp(zFog, 0.0, 1.0) * 16777215.0);\n");
        }""", "niebla por fragmento y profundidad de Z texture"),
        (r'    o.w("  o_color = clamp(outc, 0.0, 1.0);\n");',
         r"""    o.w("  o_color = clamp(outc, 0.0, 1.0);\n");
    if (u.logicOr8) {
        o.w("  uvec3 dst8 = uvec3(round(texelFetch(ss_dst, ivec2(gl_FragCoord.xy), 0).rgb * 255.0));\n");
        o.w("  uvec3 src8 = uvec3(round(o_color.rgb * 255.0));\n");
        o.w("  o_color.rgb = vec3(dst8 | src8) / 255.0;\n");
    }""", "OR de los bytes RGB"),
    ),
}
# El grabador ya calcula h sobre toda la cadena GX y la paleta vigente.
# Buscar solo donde antes se creaba una imagen. Las copias EFB salen antes.
GX_TEX_EDITS = {
    "gx_record.h": (
        ("    WordBuffer verts;","    WordBuffer verts;\n    std::vector<std::shared_ptr<const std::vector<uint16_t>>> ssIndices;", "índices por cuadro"),
        ("        verts.clear();","        verts.clear();\n        ssIndices.clear();", "soltar índices"),
        ("namespace gpu {", "namespace ss_tex { struct Request; }\nnamespace gpu {", "solicitud de lectura"),
        ("struct TexImage {", """struct TexImage {
    std::shared_ptr<ss_tex::Request> ssRequest;
    std::atomic<uint32_t> ssBytes{0};
    uint8_t ssCodec = 0; // 0 = RGBA8 original""", "codec GPU"),
    ),
    "gx_recorder.cpp": (
        ("struct DlEntry {", "struct DlEntry {\n    ss_mesh::Mesh mesh;", "malla de la lista"),
        ("        e.words.clear();","        e.words.clear();\n        e.mesh = {};", "invalidar malla"),
        ("    void replayDraws(const DlEntry& e) {", """    const bool ssMeshes = ss_mesh::enabled();
    u64 ssSaved = 0, ssLists = 0, ssWords = 0, ssTotal = 0, ssCommands = 0;
    size_t ssBudget = 65535;

    void replayDraws(DlEntry& e) {
        auto& m = e.mesh;
        if (ssMeshes && !m.indices && m.hits < 3) {
            const size_t n = e.words.size() / vtxWords(e.draws.front().flags);
            if (n < 48 || n > 65535) m.hits = 3;
            else if (m.hits < 2) ++m.hits;
            else if (n <= ssBudget) {
                ++m.hits;
                ssBudget -= n;
                if (ss_mesh::compact(m, e.words, e.draws)) {
                    // Solo se entra por drawsOnly y sin DLCHECK. Las listas
                    // que cambian registros conservan el reproductor original.
                    std::vector<DlDraw>().swap(e.draws);
                }
            }
        }""", "compactar listas reutilizadas"),
        ("        u32* cmd = appendCmds(5 * e.draws.size());",
         """        if (m.indices) {
            u32* cmd = appendCmds(6);
            cmd[0] = CMD_DRAW;
            cmd[1] = ss_mesh::triangles;
            cmd[2] = m.flags;
            cmd[3] = (u32)base;
            cmd[4] = m.count;
            cmd[5] = (u32)frame->ssIndices.size();
            frame->ssIndices.push_back(m.indices);
            frame->draws += m.draws;
            dlStats.copiedWords += e.words.size();
            ssWords += u64(m.original - m.count) * vtxWords(m.flags);
            ssSaved += m.original - m.count;
            ssCommands += m.draws - 1;
            ++ssLists;
            return;
        }
        u32* cmd = appendCmds(5 * e.draws.size());""", "emitir malla"),
        ("        frame->number = frameNumber++;",
         """        frame->number = frameNumber++;
        ssBudget = 65535;
        ssTotal += frame->verts.size();
        if (frame->number % 120 == 0) {
            port_log("[ss-mesh] activo=%u n=120 listas=%llu comandos_ahorrados=%llu vertices_ahorrados=%llu VBO_KiB=%llu ahorro_KiB=%llu",
                     unsigned(ssMeshes), (unsigned long long)ssLists, (unsigned long long)ssCommands,
                     (unsigned long long)ssSaved, (unsigned long long)(ssTotal/256), (unsigned long long)(ssWords/256));
            ssLists = ssSaved = ssWords = ssTotal = ssCommands = 0;
        }""", "medir geometría"),
        ("                    entries++;", "                    entries++;\n                    if (e.mesh.indices) bytes += 2 * e.mesh.indices->capacity();", "medir memoria de índices"),
        ('#include "tex_decode.h"', '#include "tex_decode.h"\n#include "ss_stream.h"\n#include "ss_mesh.h"', "lector de texturas"),
        ("""            if (ci) {
                u32 entries = fmt == TF_CI4 ? 16 : fmt == TF_CI8 ? 256 : 16384;
                h ^= hashBytes(tlutMem + (key.tlutAddr & (sizeof(tlutMem) - 1)), entries * 2) * 31;
            }""", """            const size_t palBytes = ci ? (fmt == TF_CI4 ? 32 : fmt == TF_CI8 ? 512 : 32768) : 0;
            const u8* pal = tlutMem + key.tlutAddr;
            std::vector<u16> wrapped;
            if (palBytes) {
                const size_t tail=sizeof(tlutMem)-key.tlutAddr;
                if (palBytes>tail) {
                    wrapped.resize(palBytes/2);
                    memcpy(wrapped.data(),pal,tail);
                    memcpy(wrapped.data()+tail/2,tlutMem,palBytes-tail);
                    pal=reinterpret_cast<const u8*>(wrapped.data());
                }
                h ^= hashBytes(pal,palBytes) * 31;
            }""", "paleta acotada de la solicitud"),
        ("    void decode(TexImage& img, const u8* src, const TexKey& key) {",
         "    void decode(TexImage& img, const u8* src, const TexKey& key, const u8* pal) {", "paleta en decodificación"),
        ("        const u16* tlut = (const u16*)(tlutMem + (key.tlutAddr & (sizeof(tlutMem) - 1)));",
         "        const u16* tlut = reinterpret_cast<const u16*>(pal);", "misma paleta para GX y TGX"),
        ("    Recorder() {", """    static ss_tex::Stream<TexImage>& stream() {
        static ss_tex::Stream<TexImage> cache(hashBytes);
        return cache;
    }

    Recorder() {
        if (ss_tex::streaming()) (void)stream();""", "arranque del lector"),
        ("        if (texCache.size() > 1024) {", """        if (ss_tex::streaming()) {
            stream().sweep(texCache,frameNumber);
        } else if (texCache.size() > 1024) {""", "caducidad por bytes"),
        ("""                e.image = std::make_shared< TexImage >();
                decode(*e.image, src, key);""",
         """                if (ss_tex::streaming()) {
                    if (!stream().request(e.image,key,h,src,total,pal,palBytes)) {
                        decode(*e.image,src,key,pal);
                        e.image->ssBytes.store(e.image->rgba.size()*4);
                    }
                } else {
                    static ss_tex::SharedPack<TexImage> ssTextures(hashBytes);
                    if (!ssTextures.get(e.image, key, h)) decode(*e.image,src,key,pal);
                }""", "consulta de texturas"),
    ),
    "gl_renderer.cpp": (
        ("    struct FrameBuffers {", "    struct FrameBuffers {\n        ss_vbo::Slot ssSlot;", "rangos por VBO"),
        ("    put(0, GL_ARRAY_BUFFER, f.verts.data(), f.verts.size() * 4);",
         """    auto& vsample=p.ssVbo;
    vsample={};
    vsample.route=ss_vbo::trial.request.load();
    const auto vstart=vsample.route ? port_host_time_ns() : 0;
    vsample.bytes=f.verts.size()*4;
    vsample.packed=vsample.route==2 && fb.ssSlot.upload(p.items,IT_DRAW,f.ssIndices,
        f.verts.data(),f.verts.size(),fb.buf[0],fb.cap[0],vsample);
    if (!vsample.packed) {
        fb.ssSlot.clear();
        put(0, GL_ARRAY_BUFFER, f.verts.data(), f.verts.size() * 4);
    }
    if (vsample.route) vsample.ns=port_host_time_ns()-vstart;""", "subida parcial de las mallas inmutables"),
        ("(GLintptr)it.firstWord * 4,", "(GLintptr)(this->cur->ssVbo.packed ? it.ssWord : it.firstWord) * 4,", "posición física de los vértices"),
        ("    std::mutex progLock;", "    std::mutex progLock;\n    std::mutex ssCacheWrite;", "candado de caché de shaders"),
        ('''    FILE* in = fopen(sShaderCachePath.c_str(), "rb");''',
         '''    FILE* in = fopen(sShaderCachePath.c_str(), "r+b");
    const bool ssWritable = in != nullptr;
    if (!in) in = fopen(sShaderCachePath.c_str(), "rb");
    bool ssComplete = false;''', "abrir caché de programas"),
        ('''                if (fread(hdr, 4, 3, in) != 3 || hdr[0] != sizeof(ShaderUid) || hdr[2] > (64u << 20)) break;''',
         '''                const size_t ssRead = fread(hdr, 1, sizeof(hdr), in);
                if (!ssRead && feof(in) && !ferror(in)) {
                    ssComplete = true;
                    break;
                }
                if (ssRead != sizeof(hdr) || hdr[0] != sizeof(ShaderUid) ||
                    !hdr[2] || hdr[2] > (64u << 20)) break;''', "distinguir fin y registro truncado"),
        ('''        fclose(in);
    }
    // Rewrite the cache with the entries that loaded; new programs are
    // appended as they are built.''',
         '''        // No reserializar programas ya verificados. Si la lectura
        // falla, preservar el archivo para el siguiente inicio.
        const bool ssClean = ssComplete && !stale && loaded == programs.size();
        if (ssClean || !ssWritable || ferror(in)) {
            if (ssClean && ssWritable && fseek(in, 0, SEEK_END) == 0) cacheOut = in;
            else fclose(in);
            port_log("gl: shader cache %s: %zu programs loaded, %zu stale", sShaderCachePath.c_str(), loaded, stale);
            port_log("[ss-shaders] modo=%s precargados=%zu", cacheOut ? "anexar" : "solo-lectura", loaded);
            return;
        }
        fclose(in);
    }
    // Caché ausente, incompleta o con entradas obsoletas: reconstruir
    // usando solo los binarios que sí fueron aceptados por el controlador.''', "anexar sin reescribir shaders válidos"),
        ('''    u32 hdr[3] = {(u32)sizeof(ShaderUid), (u32)format, (u32)got};''',
         '''    if (got <= 0 || got > len) return;
    u32 hdr[3] = {(u32)sizeof(ShaderUid), (u32)format, (u32)got};''', "descartar binario vacío"),
        ('''    fwrite(hdr, 4, 3, cacheOut);''',
         '''    std::lock_guard<std::mutex> ssGuard(ssCacheWrite);
    fwrite(hdr, 4, 3, cacheOut);''', "serializar las entradas de caché"),
        ('''            std::lock_guard<std::mutex> lock(progLock);
            programs[uid] = prog;
            pendingPrograms.erase(uid);
            storeBinary(uid, prog);''',
         '''            {
                std::lock_guard<std::mutex> lock(progLock);
                programs[uid] = prog;
                pendingPrograms.erase(uid);
            }
            storeBinary(uid, prog);''', "publicar antes de guardar el programa asíncrono"),
        ('''    std::lock_guard<std::mutex> lock(progLock);
    programs[uid] = prog;
    pendingPrograms.erase(uid);
    storeBinary(uid, prog);''',
         '''    {
        std::lock_guard<std::mutex> lock(progLock);
        programs[uid] = prog;
        pendingPrograms.erase(uid);
    }
    storeBinary(uid, prog);''', "no retener la tabla durante la escritura síncrona"),
        ("    if (a.uid != b.uid || a.prim != b.prim", """    if (a.copyPixFmt!=b.copyPixFmt) return false;
    if (a.uid != b.uid || a.prim != b.prim""", "separar formatos del EFB"),
        ("a.depthWrite != b.depthWrite", "((a.depthTest || !(ss_copies::batches()&1)) && a.depthWrite != b.depthWrite)", "profundidad inactiva"),
        ("""                it.texMode0[t] = used ? bp[m0[t]] : 0;
                it.texMode1[t] = used ? bp[m0[t] + 4] : 0;""",
         """                it.texMode0[t] = used ? bp[m0[t]] : 0;
                it.texMode1[t] = used ? bp[m0[t] + 4] : 0;
                if (ss_copies::batches()&1) {
                    // sampler() consume 8 y 16 bits. El sesgo del shader sigue en el registro GX.
                    it.texMode0[t]&=0xffu;
                    it.texMode1[t]&=0xffffu;
                }""", "comparar únicamente los bits del sampler GLES"),
        ("struct Renderer::Impl {", '#include "ss_menu.h"\nstruct Renderer::Impl {\n    ss_menu::Cache ssMenu;\n    ss_mrt::Pipeline ssMrt;', "superficies del menú"),
        ("""    } else {
        bool half = (ctrl >> 9) & 1;""",
         """    } else if (!ssCached) {
        bool half = (ctrl >> 9) & 1;""", "conservar el borrado en aciertos del menú"),
        ("        glInvalidateFramebuffer(GL_FRAMEBUFFER, 1, color);  // the copy covers it",
         """        ssMenu.invalidate(GL_FRAMEBUFFER,color,ssMeasure,ssNoInvalidate,ssBind,ssTrace ? ssTrace->bound : 0);
        if (ssTrace && ssTrace->postFx) {
            auto& totals=ss_postfx::test.counts;
            totals.hint+=port_host_time_ns()-ssTrace->bound;
            ++totals.copies;
            totals.saved+=unsigned(ssNoInvalidate);
        }""", "destino completo de menú"),
        ("struct CopyTex {", "struct CopyTex {\n    GLenum format = GL_RGBA8;", "tipo de destino EFB"),
        ("    CopyTex& copyTex(u64 key, int w, int h);",
         "    GLint ssPairLoc=-1;\n    CopyTex& copyTex(u64 key, int w, int h, GLenum format=GL_RGBA8);", "firma de copias"),
        ("CopyTex& Renderer::Impl::copyTex(u64 key, int w, int h) {",
         "CopyTex& Renderer::Impl::copyTex(u64 key, int w, int h, GLenum format) {", "destino por formato"),
        ("if (c.tex && (c.w != w || c.h != h))", "if (c.tex && (c.w != w || c.h != h || c.format != format))", "reutilización compatible"),
        ("        glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, w, h);",
         "        c.format=format;\n        ss_render::storage(format,w,h);", "almacenamiento de canales"),
        ("        CopyTex& dst = copyTex(copyKey(copySlot, (cp[3] & 0xFFFFFF) << 5), dw, dh);", "", "posponer hasta conocer los canales"),
        ("        glBindFramebuffer(GL_FRAMEBUFFER, dst.fbo);",
         """        const bool compact=(ss_render::flags() & 1) && !dumpingCopies && !vr;
        // En A/B conservar el mismo almacenamiento en ambas fases para
        // que cambiar de ruta no recicle el FBO. El blit lee alfa como 1.
        const bool postOpaque=mode==1 && (ssDirect ||
            (ss_copies::postMode()==2 && !vr && !dumpingCopies &&
             ss_copies::largePost(it,src.width,src.height)));
        const GLenum format=(postOpaque || (ssDirect && !(it.copyPixFmt&7))) ? ss_render::opaque :
                            (compact ? ss_render::format(mode) : GLenum(GL_RGBA8));
        if (ssDirect) glActiveTexture(GL_TEXTURE0);
        CopyTex& dst=copyTex(copyKey(copySlot,(cp[3]&0xFFFFFF)<<5),dw,dh,format);
        ss_render::profile.saved+=uint64_t(dw)*dh*(4-ss_render::bpp(dst.format));
        const bool ssMeasure=ssTrace && ssMenu.pattern && ss_menu::Cache::tile(it);
        const auto ssBind=ssMeasure ? port_host_time_ns() : 0;
        if (ssDirect) {
            glBindFramebuffer(GL_READ_FRAMEBUFFER,src.fbo);
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER,dst.fbo);
            if (ssTrace) ssTrace->bound=port_host_time_ns();
            const GLenum attachment=GL_COLOR_ATTACHMENT0;
            ssMenu.invalidate(GL_DRAW_FRAMEBUFFER,&attachment,ssMeasure,ssNoInvalidate,ssBind,ssTrace ? ssTrace->bound : 0);
            glDisable(GL_SCISSOR_TEST);
            if (ssTrace) ssTrace->ready=port_host_time_ns();
            // Memoria GX de arriba hacia abajo. El blit invierte el eje vertical.
            glBlitFramebuffer(sx0,sy1,sx1,sy0,0,0,dw,dh,GL_COLOR_BUFFER_BIT,GL_NEAREST);
        } else {
        glBindFramebuffer(GL_FRAMEBUFFER, dst.fbo);
        if (ssTrace) ssTrace->bound=port_host_time_ns();""", "destino del blit o del shader"),
        ("""        glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        if (dumpingCopies && copyDumpDir) {""",
         """        if (ssTrace) ssTrace->ready=port_host_time_ns();
        glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        }
        if (ssTrace) ssTrace->submitted=port_host_time_ns();
        if (dumpingCopies && copyDumpDir) {""", "medir envío de copia"),
        ("        glBindTexture(GL_TEXTURE_2D, src.color);",
         "        glBindTexture(GL_TEXTURE_2D, compact && zcopy ? src.depth : src.color);", "solo origen Z"),
        ("        glBindTexture(GL_TEXTURE_2D, src.depth);",
         "        glBindTexture(GL_TEXTURE_2D, compact && !zcopy ? src.color : src.depth);", "solo origen color"),
        ("    void doCopy(const Item& it, EfbTarget& src, Renderer& r, bool vr);",
         "    void doCopy(const Item& it, EfbTarget& src, Renderer& r, bool vr, bool ssGrouped=false, bool ssDirect=false, ss_copies::Trace* ssTrace=nullptr, bool ssCached=false, bool ssNoInvalidate=false, bool ssLateClear=false);", "firma de grupo"),
        ("void Renderer::Impl::doCopy(const Item& it, EfbTarget& src, Renderer& r, bool vr) {",
         "void Renderer::Impl::doCopy(const Item& it, EfbTarget& src, Renderer& r, bool vr, bool ssGrouped, bool ssDirect, ss_copies::Trace* ssTrace, bool ssCached, bool ssNoInvalidate, bool ssLateClear) {", "grupo de color"),
        ("""        glDisable(GL_SCISSOR_TEST);
        glDisable(GL_BLEND);
        glDisable(GL_DEPTH_TEST);
        glDisable(GL_CULL_FACE);
        glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
        glUseProgram(copyProgram);""",
         """        if (!ssGrouped) {
            glDisable(GL_SCISSOR_TEST);
            glDisable(GL_BLEND);
            glDisable(GL_DEPTH_TEST);
            glDisable(GL_CULL_FACE);
            glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
            glUseProgram(copyProgram);
            glBindSampler(0,0);
            glBindSampler(1,0);
            glBindVertexArray(copyVao);
        }""", "estado común del grupo"),
        ("""        glBindSampler(0, 0);
        glActiveTexture(GL_TEXTURE1);
        glBindTexture(GL_TEXTURE_2D, compact && !zcopy ? src.color : src.depth);
        glBindSampler(1, 0);
        glBindVertexArray(copyVao);""",
         """        // copyTex puede haber cambiado la textura activa al crear el destino.
        glActiveTexture(GL_TEXTURE1);
        glBindTexture(GL_TEXTURE_2D, compact && !zcopy ? src.color : src.depth);""", "restaurar ambas fuentes"),
        ("    if (clear) {", "    if (clear && !ssLateClear) {", "aplazar borrado de la fila"),
        ("    for (const Item& it : items) {",
         """    auto& regionTest=ss_region::trial;
    ss_region::Box ssRegion;
    const bool ssCanClip=regionTest.mode && ssFlat && !gTunaDebugView &&
                         efb.width==640 && efb.height==528 && ss_efb::fetch.enabled() &&
                         (ss_efb::mode()&1) && sTunaSSReinterpretProg;
    ss_menu::Row ssRow;
    ss_mrt::Batch<Item> ssTiles;
    const bool ssMeasureTiles=ss_mrt::trial.mode && !(ssBatches&4);
    const bool ssUseMrt=ssMeasureTiles && ss_mrt::trial.active();
    if (ssMenu.wide) ++ss_menu::rowStats.eligible;
    const bool ssRows=ssMenu.wide && ss_menu::rowStats.active();
    for (size_t ssIndex=0;ssIndex<items.size();++ssIndex) {
        if (ssRows && ssIndex>=ssRow.end && ss_menu::Cache::tile(items[ssIndex])) {
            if (ssIndex && items[ssIndex-1].type==IT_DRAW)
                ssRow.plan(*this->cur,ssIndex,ssOrdinal,ssPlan);
            else ++ss_menu::rowStats.plan.noDraw;
        }
        const bool ssInRow=ssIndex<ssRow.end;
        const Item& it=ssInRow ? *ssRow.order[ssIndex-ssRow.begin] : items[ssIndex];""",
         "orden de la fila independiente"),
        ("    int stopAfter = gDebugStopAfterDraws;",
         """    int stopAfter = gDebugStopAfterDraws;
    static const bool noCopies = debugEnv("PETARI_NOCOPY") != nullptr;
    const bool ssFlat=!eye && !dumpingCopies && !noCopies && stopAfter<0 && hudMode==HudMode::Inline;
    const auto ssFirstDraw=ss_render::profile.draws;
    const auto ssFirstGroup=ss_menu::rowStats.groups;
    const bool ssRecords=gVsDataTextures && ss_record::mode();
    const bool ssUniform=ssRecords && ssFlat && !gTunaDebugView && ss_record::window.active();
    const unsigned ssMode=ssFlat ? ss_copies::flags() : 0;
    const unsigned ssBatches=ssFlat ? ss_copies::batches() : 0;
    const auto ssMenuStart=port_host_time_ns();
    ssMenu.begin(*this->cur,ssFlat && !gTunaDebugView,efb.width,efb.height,ss_menu::mode());
    ssMenu.cost+=port_host_time_ns()-ssMenuStart;
    ss_copies::Segment ssSegment;
    ss_copies::Plan ssPlan;
    unsigned ssOrdinal=0;
    const Item* ssGroupNext=nullptr;
    if (ssMode&3) {
        const auto start=port_host_time_ns();
        ssPlan.prepare(items,IT_DRAW,IT_COPY,ssMode,isKeptEfbCopy);
        ss_copies::stats.planning+=port_host_time_ns()-start;
    }""", "analizar escrituras y lecturas del cuadro"),
        ("""            static const bool noCopies = debugEnv("PETARI_NOCOPY") != nullptr;  // perf experiments
            if (noCopies && !((it.copy[9] >> 14) & 1)) continue;
            doCopy(it, *cur, r, eye != nullptr);
            glBindFramebuffer(GL_FRAMEBUFFER, cur->fbo);""",
         """            if (noCopies && !(it.copy[9]&ss_copies::xfb)) continue;
            const auto phase=(it.copy[9]&ss_copies::xfb) ? ss_render::Display :
                             ((it.copyPixFmt&7)==3 ? ss_render::Depth : ss_render::Color);
            const auto action=ssPlan.at(ssOrdinal++);
            bool cached=false,noInvalidate=false;
            if (action==ss_copies::Write && (ssMenu.active || ssMenu.probe.active) && ss_menu::Cache::tile(it)) {
                const auto begin=port_host_time_ns();
                const u32 addr=(it.copy[3]&ss_copies::mask)<<5;
                if (!isKeptEfbCopy(addr)) {
                    if (ssMenu.probe.active) ssMenu.observe(*this->cur,it);
                    else if (ssMenu.active&2) {
                        auto found=copies.find(copyKey(copySlot,addr));
                        const bool live=found!=copies.end() && found->second.tex &&
                            found->second.w==32 && found->second.h==32 &&
                            found->second.format==((ssBatches&4) ? ss_render::opaque : GLenum(GL_RGBA8));
                        cached=ssMenu.reuse(*this->cur,it,live);
                        if (cached && ssMenu.twoDepth) ++ss_z2::trial.counts.hits;
                        if (cached) found->second.frame=this->cur->number;
                    }
                    noInvalidate=!cached && (ssMenu.active&1);
                    if (noInvalidate) ++ssMenu.avoided;
                }
                ssMenu.cost+=port_host_time_ns()-begin;
            }
            const auto ssCopyStart=port_host_time_ns();
            const bool rowEnd=ssInRow && ssIndex+1==ssRow.end;
            // Row::plan ya excluyó lecturas, solapamientos, duplicados,
            // operaciones Z y destinos conservados. Las copias cierran
            // la fila y siguen sin intercalarse con ningún dibujo.
            const bool ssStaged=ssInRow && ssUseMrt;
            if (ssInRow && ssMeasureTiles && !cached)
                ssTiles.items[ssTiles.size++]=&it;
            const Item* next=ssInRow && !rowEnd ? ssRow.order[ssIndex+1-ssRow.begin] : &it+1;
            const bool adjacent=!rowEnd && next!=items.data()+items.size() && next->type==IT_COPY &&
                                (ssInRow || next->copyPixFmt==it.copyPixFmt);
            const bool large=ssFlat && !gTunaDebugView && ss_copies::largePost(it,cur->width,cur->height);
            const bool direct=!cached && action==ss_copies::Write &&
                ((large && ss_copies::stats.postBlit()) || ss_copies::direct(it,ssBatches,cur->width,cur->height));
            ss_copies::Trace trace;
            const bool group=!direct && ssGroupNext==&it && phase==ss_render::Color;
            ssGroupNext=nullptr;
            if (cached) {
                // El color ya está en su destino. Dentro de una fila se
                // conserva el borrado de color/Z para el final del grupo.
                if (!ssInRow && (it.copy[9]&ss_copies::clear)) doCopy(it,*cur,r,false,false,false,nullptr,true);
            } else if (ssStaged) {
                // La última posición puede ser un acierto de caché.
                ++ss_menu::rowStats.issued;
            } else if (action==ss_copies::Write) {
                if (ss_postfx::test.mode && ssFlat && !gTunaDebugView && !direct &&
                    !noInvalidate && phase==ss_render::Color &&
                    ss_postfx::eligible(it,cur->width,cur->height)) {
                    trace.postFx=true;
                    noInvalidate=ss_postfx::test.active();
                }
                doCopy(it,*cur,r,eye!=nullptr,group,direct,phase==ss_render::Color ? &trace : nullptr,false,noInvalidate,ssInRow);
                if (ssInRow) ++ss_menu::rowStats.issued;
                if (group) ++ss_copies::stats.grouped;
                if (!direct && (ssMode&4) && adjacent && phase==ss_render::Color && (ssInRow || !(it.copy[9]&ss_copies::clear)))
                    ssGroupNext=next;
            } else if (action==ss_copies::Dead) ++ss_copies::stats.dead;
            else ++ss_copies::stats.reused;
            // Incluso al omitir la última copia del grupo se debe restaurar el EFB.
            if (rowEnd) {
                if (ssMeasureTiles) {
                    const unsigned issued=ssTiles.size;
                    ssTiles.finish(ssUseMrt,[&](const Item* const* parts,unsigned n) {
                        GLuint targets[4]{};
                        GLint x[4]{};
                        for (unsigned j=0;j<n;++j) {
                            const auto* cp=parts[j]->copy;
                            const u32 addr=(cp[3]&ss_copies::mask)<<5;
                            targets[j]=copyTex(copyKey(copySlot,addr),32,32,GL_RGBA8).tex;
                            x[j]=GLint(cp[1]&1023);
                        }
                        return ssMrt.draw(copyVao,cur->color,cur->height-456-1,targets,x,n);
                    },[&](const Item& tile) {
                        doCopy(tile,*cur,r,false,false,false,nullptr,false,false,true);
                    });
                    if (ssUseMrt && issued) {
                        // Costo conjunto. No atribuir una pasada a un solo destino.
                        ss_copies::stats.issued+=issued;
                        ss_render::profile.calls[ss_render::Color]+=issued;
                        ss_render::profile.ns[ss_render::Color]+=port_host_time_ns()-ssCopyStart;
                    }
                }
                glBindFramebuffer(GL_FRAMEBUFFER,cur->fbo);
                for (unsigned j=0;j<ssRow.count;++j) {
                    const Item& pending=*ssRow.pending[j];
                    if (!(pending.copy[9]&ss_copies::clear)) continue;
                    doCopy(pending,*cur,r,false,false,false,nullptr,true);
                    ++ss_menu::rowStats.clears;
                }
            } else if (ssInRow || ((ss_render::flags()&2) && !eye && !noCopies && !dumpingCopies && adjacent))
                ++ss_render::profile.joins;
            else if ((ssMode&4) && (it.copy[9]&ss_copies::clear))
                ++ss_render::profile.joins; // doCopy ya restauró el EFB para el borrado
            else glBindFramebuffer(GL_FRAMEBUFFER,cur->fbo);
            if (!ssStaged && !cached && action==ss_copies::Write) {
                const auto ns=port_host_time_ns()-ssCopyStart;
                if (trace.postFx) {
                    auto& totals=ss_postfx::test.counts;
                    totals.bind+=trace.bound-ssCopyStart;
                    totals.total+=ns;
                }
                ss_render::profile.ns[phase]+=ns;
                ++ss_render::profile.calls[phase];
                if (phase==ss_render::Color)
                    ss_copies::stats.record(ssOrdinal,it,ssCopyStart,ns,ssSegment,trace,direct,large);
            }
            ssSegment={};
            if (direct && (ssBatches&1)) {
                // Un blit no toca programa, VAO, mezcla ni samplers. copyTex puede
                // eliminar un nombre GL ligado a cualquier unidad y crear otro.
                std::fill_n(gs.tex,8,~0u);
                gs.unit=0;
                gs.scissorOn=-1;
                gs.sc[2]=-1;
                gs.depthMask=gs.colorMask=-1;
                ++ss_copies::stats.keptState;
                continue;
            }""", "agrupar copias EFB"),
        ("    std::vector<u32> indices;", "    ss_vbo::Sample ssVbo;\n    bool ssSmall=false;\n    std::vector<u32> indices;", "ancho de índice"),
        ("    put(2, GL_ELEMENT_ARRAY_BUFFER, p.indices.data(), p.indices.size() * 4);",
         """    static thread_local std::vector<uint16_t> ssShort;
    p.ssSmall=(ss_render::flags()&4) && ss_render::pack(p.indices,ssShort);
    if (p.ssSmall) put(2,GL_ELEMENT_ARRAY_BUFFER,ssShort.data(),ssShort.size()*2);
    else put(2,GL_ELEMENT_ARRAY_BUFFER,p.indices.data(),p.indices.size()*4);""", "subida de índices"),
        ("            glUseProgram(prog);\n            lastProgram = prog;",
         "            ++ssSegment.programs;\n            ++ss_render::profile.programs;\n            glUseProgram(prog);\n            lastProgram = prog;", "medición de programas"),
        ("        glDrawElements(it.prim, (GLsizei)it.idxCount, GL_UNSIGNED_INT, (const void*)((uintptr_t)it.idxOffset * 4));",
         """        ++ssSegment.draws;
        ssSegment.last=prog;
        if (it.prim==GL_TRIANGLES) ssSegment.triangles+=it.idxCount/3;
        ++ss_render::profile.draws;
        const bool small=this->cur->ssSmall;
        glDrawElements(it.prim,(GLsizei)it.idxCount,small ? GL_UNSIGNED_SHORT : GL_UNSIGNED_INT,
                       (const void*)(uintptr_t(it.idxOffset)*(small ? 2 : 4)));""", "dibujo de índices"),

        ("""            u32 prim = c[0], flags = c[1], first = c[2], count = c[3];
            c += 4;""",
         """            u32 prim = c[0], flags = c[1], first = c[2], count = c[3];
            c += 4;
            const ss_mesh::Indices* ssIdx = nullptr;
            u32 ssKey = 0;
            if (prim == ss_mesh::triangles) {
                if (c == end || *c >= f.ssIndices.size()) { c = end; break; }
                ssKey = *c + 1;
                ssIdx = f.ssIndices[*c++].get();
                prim = 0x90;
            }""", "leer índices inmutables"),
        ("    u32 idxOffset, idxCount;", "    u32 idxOffset, idxCount;\n    u32 ssRecord, ssMesh, ssWord;", "registro compartido del lote"),
        ("                    it.firstOrdinal = ordinal;", "                    it.firstOrdinal = ordinal;\n                    it.ssRecord = lastDrawRec;", "lote separado del mismo estado"),
        ("                it.firstOrdinal = firstOrdinal;", "                it.firstOrdinal = firstOrdinal;\n                it.ssRecord = rec;", "primer registro del lote"),
        ("        glUniform1ui(ordinalLoc, it.firstOrdinal);",
         """        u32 ssArgument=it.firstOrdinal;
        if (ssRecords && ordinalLoc>=0)
            ssArgument=ss_record::window.uniform(it.firstOrdinal,it.ssRecord,it.idxCount,ssUniform);
        glUniform1ui(ordinalLoc, ssArgument);""", "registro directo del lote"),
        ("                appendIndices(kind, ordinal - b->firstOrdinal, count);",
         """                if (!b->draws) b->ssMesh=ssKey;
                if (b->ssRecord!=lastDrawRec) b->ssRecord=ss_record::mixed;
                if (ssIdx) ss_mesh::append(indices, ordinal - b->firstOrdinal, *ssIdx);
                else appendIndices(kind, ordinal - b->firstOrdinal, count);""", "malla del mismo estado"),
        ("            appendIndices(kind, firstOrdinal - b->firstOrdinal, count);",
         """            if (!b->draws) b->ssMesh=ssKey;
            if (b->ssRecord!=rec) b->ssRecord=ss_record::mixed;
            if (ssIdx) ss_mesh::append(indices, firstOrdinal - b->firstOrdinal, *ssIdx);
            else appendIndices(kind, firstOrdinal - b->firstOrdinal, count);""", "malla de un nuevo estado"),
        ('#include "gl_renderer.h"', '#include "gl_renderer.h"\n#include "ss_upload.h"\n#include "ss_stream.h"\n#include "ss_efb.h"\n#include "ss_mesh.h"\n#include "ss_copies.h"\n#include "ss_record.h"\n#include "ss_z2.h"\n#include "ss_mrt.h"\n#include "ss_vbo_gles.h"\n#include "ss_region.h"', "subida de texturas"),
        ("void Renderer::Impl::init() {", "void Renderer::Impl::init() {\n    ss_tex::probe();", "detección ASTC"),
        ("""        const u32* px = img->rgba.data();
        u32 w = img->width, h = img->height;
        for (u32 l = 0; l < img->levels; l++) {
            glTexImage2D(GL_TEXTURE_2D, (GLint)l, GL_RGBA8, (GLsizei)w, (GLsizei)h, 0, GL_RGBA, GL_UNSIGNED_BYTE, px);
            px += (size_t)w * h;
            w = w > 1 ? w / 2 : 1;
            h = h > 1 ? h / 2 : 1;
        }""", "        ss_tex::finish(*img);\n        ss_tex::upload(*img);", "niveles de textura GPU"),
    ),
}


GX_CMAKE_RX = re.compile(r'set\(TUNA_GX_DIR "\$\{CMAKE_CURRENT_LIST_DIR\}/\.\./\.\./tuna_gx" CACHE PATH\s*\n\s*"[^"\n]*"\)')
GX_CMAKE_NEW = ('set(TUNA_GX_DIR "${CMAKE_CURRENT_LIST_DIR}/../tuna_gx" CACHE PATH\n'
                '    "tuna-skyward: copia propia de tuna_gx dentro del runtime del juego" FORCE)')


# Esta prueba es opcional. Una variante de host.cpp no debe desactivar el resto de GX.
PRESENT_EDITS = {
    "gl_renderer.cpp": (
        ('#include "gl_renderer.h"', '#include "gl_renderer.h"\n#include "ss_present.h"\n#include "ss_xfb.h"'),
        ('    ss_menu::Cache ssMenu;', '''    ss_menu::Cache ssMenu;
    Item ssPendingXfb{};'''),
        ('void Renderer::destroyTarget(EfbTarget& t) {', '''void Renderer::destroyTarget(EfbTarget& t) {
    if (ss_xfb::view.tex==t.color) ss_xfb::view={};'''),
        ('        if (!vr) {', '        if (!vr && !ssCached) {'),
        ('    // Start of frame: the EFB is cleared', '''    auto& ssXfb=ss_xfb::trial;
    auto& ssView=ss_xfb::view;
    if (ssView.tex) {
        // Un cuadro grabado puede terminar antes de GXCopyDisp. Guardar
        // la imagen anterior si falta su reemplazo, antes de tocar el EFB.
        bool replace=false;
        if (!eye && !dumpingCopies && !gTunaDebugView && gDebugStopAfterDraws<0 &&
            hudMode==HudMode::Inline && ssView.fbo==efb.fbo) {
            for (auto i=items.rbegin();i!=items.rend();++i) {
                if (i->type==IT_COPY && (i->copy[9]&ss_copies::xfb)) {
                    replace=true;
                    break;
                }
            }
        }
        EfbTarget previous{};
        previous.fbo=ssView.fbo;
        previous.color=ssView.tex;
        previous.width=kEfbW;
        previous.height=kEfbH;
        ssView={};
        if (!replace) ++ssXfb.counts.restored;
        // ssCached conserva el borrado GX de color, alfa y Z, sin blit.
        if (!replace || (ssPendingXfb.copy[9]&ss_copies::clear))
            doCopy(ssPendingXfb,previous,r,false,false,false,nullptr,replace);
    }

    // Start of frame: the EFB is cleared'''),
        ('            if (cached) {', '''            bool useView=false;
            if (ssXfb.mode && phase==ss_render::Display) {
                ++ssXfb.counts.displays;
                const int x=it.copy[1]&1023, y=(it.copy[1]>>10)&1023;
                const int w=1+(it.copy[2]&1023), h=1+((it.copy[2]>>10)&1023);
                size_t tail=ssIndex+1;
                while (tail<items.size() && items[tail].type==IT_MARKER) ++tail;
                if (ssFlat && !gTunaDebugView && !ssInRow && tail==items.size() &&
                    action==ss_copies::Write && cur==&efb && efb.color &&
                    efb.width==kEfbW && efb.height==kEfbH && x+w<=kEfbW && y+h<=kEfbH) {
                    ++ssXfb.counts.eligible;
                    useView=ssXfb.active() && ss_xfb::program;
                    if (useView) {
                        ++ssXfb.counts.direct;
                        ssPendingXfb=it;
                        ssView={efb.color,efb.fbo,x,kEfbH-y-h,w,h};
                    }
                }
            }
            if (useView) {
                // El host conserva la vista para las repeticiones de la VI.
            } else if (cached) {'''),
        ('    if (ss_pack24::trial.mode) {', '''    if (ssXfb.mode) {
        auto& c=ssXfb.counts;
        ++c.frames;
        c.render+=ssElapsed;
        c.batches+=ss_render::profile.draws-ssFirstDraw;
        c.indices+=this->cur->indices.size();
    }
    if (ss_pack24::trial.mode) {'''),
        ('    std::condition_variable takenCv;', '    ss_present::Ready ssReady;\n    std::condition_variable takenCv;'),
        ('        built = std::move(out);', '        built = std::move(out);\n        ssReady.cv.notify_one();'),
        ('static Renderer::Impl* sImpl;', '''static Renderer::Impl* sImpl;

void ssWaitPrepared() {
    if (sImpl) sImpl->ssReady.wait(sImpl->workLock, sImpl->built);
}'''),
    ),
    "host.cpp": (
        ('#include "gl_renderer.h"', '#include "gl_renderer.h"\n#include "ss_present.h"\n#include "ss_xfb.h"\n#include "ss_postfx.h"\n#include "ss_record.h"\n#include "ss_z2.h"\n#include "ss_mrt.h"\n#include "ss_vbo.h"\n#include "ss_region.h"\n#include "ss_pack24.h"'),
        ('    glLinkProgram(sBlitProg);', '''    glLinkProgram(sBlitProg);
    const unsigned ssMode=ss_xfb::requested();
    ss_xfb::trial={};
    ss_xfb::view={};
    if (ssMode && ss_xfb::init(v)) ss_xfb::trial.mode=ssMode;
    if (getenv("TUNA_SS_XFB"))
        port_log("[ss-xfb-inicio] modo=%u shader=%u",ss_xfb::trial.mode,unsigned(ss_xfb::program!=0));'''),
        ('''    glUseProgram(sBlitProg);
    glUniform1f(sBlitFlip, sFlip ? 1.0f : 0.0f);''', '''    if (ss_xfb::view.tex && tex==ss_xfb::view.tex) ss_xfb::bind(sFlip);
    else {
        glUseProgram(sBlitProg);
        glUniform1f(sBlitFlip, sFlip ? 1.0f : 0.0f);
    }'''),
        ('        GLuint tex = r.xfbTexture() ? r.xfbTexture() : sEfb.color;',
         '''        GLuint tex = ss_xfb::view.tex ? ss_xfb::view.tex :
                     (r.xfbTexture() ? r.xfbTexture() : sEfb.color);'''),
        ('    gpu::setShaderCachePath(sShaderCache.c_str());', '''    if (gpu::gVsDataTextures && ss_record::mode())
        sShaderCache = cache + "/shaders-vstex-registro.bin";
    gpu::setShaderCachePath(sShaderCache.c_str());'''),
        ('    bool wasBlack = false;', '''    bool wasBlack = false;
    ss_present::Policy ssPolicy(getenv("TUNA_SS_PRESENTA"));
    ss_present::DrawState ssDraw;
    auto& ssMrt=ss_mrt::trial;
    const unsigned ssRegMode=gpu::gVsDataTextures ? ss_record::mode() : 0;
    if (getenv("TUNA_SS_REGISTRO"))
        port_log("[ss-registro-inicio] modo=%u vstex=%u",ssRegMode,unsigned(gpu::gVsDataTextures));
    auto& ssXfb=ss_xfb::trial;
    auto& ssPack=ss_pack24::trial;
    auto& ssRegion=ss_region::trial;
    ssRegion.start(getenv("TUNA_SS_REGION"));
    if (getenv("TUNA_SS_REGION")) port_log("[ss-region-inicio] modo=%u",ssRegion.mode);
    auto& ssVbo=ss_vbo::trial;
    ssVbo.start(getenv("TUNA_SS_VBO"));
    if (getenv("TUNA_SS_VBO")) port_log("[ss-vbo-inicio] modo=%u",ssVbo.mode);
    auto& ssZ2=ss_z2::trial;
    ssZ2.start(getenv("TUNA_SS_Z2"));
    if (getenv("TUNA_SS_Z2")) port_log("[ss-z2-inicio] modo=%u",ssZ2.mode);
    auto& ssFx=ss_postfx::test;
    ssFx.start(getenv("TUNA_SS_POSTFX"));
    if (ssFx.mode==2 && ssPolicy.setting==2) {
        port_log("[ss-postfx] prueba desactivada por PRESENTA=2");
        ssFx.start(nullptr);
    }'''),
        ('        const bool draw = (!black && (fresh || (!rendered && r.hasFrame()))) || (black && fresh && r.frameMakesTexCopies());',
         '        const bool draw = ssDraw.take(black,fresh,r.hasFrame(),black && fresh && r.frameMakesTexCopies());'),
        ('        SDL_Event ev;\n        while (SDL_PollEvent(&ev)) {', '''        SDL_Event ev;
        bool ssWindowEvent = false;
        while (SDL_PollEvent(&ev)) {
            if (ev.type == SDL_WINDOWEVENT) ssWindowEvent = true;'''),
        ('        if (!draw && !sVsync && black == wasBlack) {', '''        // Antes de repetir la imagen, esperar al productor sin retener workLock.
        // Volver por SDL para procesar entrada, salida y cambios de pantalla.
        if (!draw && !fresh && ssPolicy.active &&
            ssPolicy.canWait(a2, sVsync, black, wasBlack, r.hasFrame(),
                             sShotPending, ssWindowEvent, gpu::tunaDebugViews())) {
            gpu::ssWaitPrepared();
            ++ssPolicy.window.waits;
            ssPolicy.window.waitSeconds += nowS() - a2;
            tUpd += a1 - a0;
            continue;
        }
        if (!draw && !sVsync && black == wasBlack) {'''),
        ('        wasBlack = black;', '''        wasBlack = black;
        if (ssPolicy.setting || ssFx.mode || ssRegMode || ssZ2.mode || ssVbo.mode || ssRegion.mode || ssPack.mode || ssXfb.mode || ssMrt.mode) ssPolicy.swap(a4, black, fresh && draw);'''),
        ('            statWaits = wt;', '''            if (ssPolicy.setting || ssFx.mode || ssRegMode || ssZ2.mode || ssVbo.mode || ssRegion.mode || ssPack.mode || ssXfb.mode || ssMrt.mode) {
                const auto& w = ssPolicy.window;
                port_log("[ss-presenta] modo=%u ruta=%u vsync=%u segundos=%.3f nuevas=%u fps=%.2f repetidas=%u negras=%u esperas=%u espera_ms=%.1f intervalos=%u p95_ms=%u",
                         ssPolicy.setting, unsigned(ssPolicy.active), unsigned(sVsync), dt,
                         w.fresh, w.fresh / dt, w.repeated, w.black, w.waits,
                         w.waitSeconds * 1000, w.samples, w.p95());
                ssPolicy.next();
            }
            if (ssFx.mode) {
                const auto& c=ssFx.counts;
                const double n=c.frames ? c.frames : 1;
                port_log("[ss-postfx] modo=%u ruta=%u paso=%u cuadros=%u lotes=%.1f aptas=%u evitadas=%u enlace_ms=%.3f aviso_ms=%.3f copias_ms=%.3f render_ms=%.3f",
                         ssFx.mode, unsigned(ssFx.active()), ssFx.step, c.frames, c.draws/n,
                         c.copies, c.saved, c.bind/1e6/n, c.hint/1e6/n, c.total/1e6/n, c.render/1e6/n);
                ssFx.next();
            }
            if (ssRegMode) {
                auto& w=ss_record::window;
                const double frames=w.frames ? w.frames : 1;
                port_log("[ss-registro] modo=%u ruta=%u paso=%u cuadros=%u lotes=%u aptos=%u directos=%u indices=%llu indices_aptos=%llu render_ms=%.3f",
                         ssRegMode,unsigned(w.active()),w.step,w.frames,w.draws,w.eligible,w.sent,
                         (unsigned long long)w.indices,(unsigned long long)w.eligibleIndices,w.renderNs/1e6/frames);
                w.next();
            }
            if (ssMrt.mode) {
                const auto& m=ssMrt.counts;
                const double n=m.frames ? m.frames : 1;
                port_log("[ss-mrt] modo=%u ruta=%u paso=%u cuadros=%u aptos=%u filas=%u candidatas=%u salidas=%u pasadas=%u respaldo=%u render_ms=%.3f lotes=%.1f indices=%.1f",
                         ssMrt.mode,unsigned(ssMrt.active()),ssMrt.step,m.frames,m.eligible,
                         m.rows,m.tiles,m.outputs,m.draws,m.failed,m.ns/(1e6*n),m.batches/n,m.indices/n);
                ssMrt.next();
            }
            if (ssZ2.mode) {
                const auto& c=ssZ2.counts;
                const double n=c.matched ? c.matched : 1;
                port_log("[ss-z2] modo=%u ruta=%u paso=%u cuadros=%u patron=%u aciertos=%u grupos=%u lotes=%.1f render_ms=%.3f",
                         ssZ2.mode,unsigned(ssZ2.active()),ssZ2.step,c.frames,c.matched,c.hits,c.groups,
                         c.draws/n,c.renderNs/1e6/n);
                ssZ2.next();
            }
            if (ssVbo.mode) {
                const auto& v=ssVbo;
                const double n=v.frames ? v.frames : 1;
                port_log("[ss-vbo] modo=%u ruta=%u paso=%u cuadros=%u prueba=%u parciales=%u aciertos=%llu total_KiB=%.2f ahorro_KiB=%.2f subida_ms=%.3f render_ms=%.3f lotes=%.1f indices=%.1f",
                         v.mode,unsigned(v.request.load()==2),v.step,v.frames,v.fast,v.packed,
                         (unsigned long long)v.hits,v.bytes/1024.0/n,v.saved/1024.0/n,
                         v.ns/1e6/n,v.render/1e6/n,v.draws/n,v.indices/n);
                ssVbo.next();
            }
            if (ssRegion.mode) {
                const auto& c=ssRegion.counts;
                const double n=c.frames ? c.frames : 1;
                port_log("[ss-region] modo=%u ruta=%u paso=%u cuadros=%u cambios=%u pares=%u recortes=%u pixeles=%.0f render_ms=%.3f lotes=%.1f indices=%.1f",
                         ssRegion.mode,unsigned(ssRegion.active()),ssRegion.step,c.frames,
                         c.changes,c.pairs,c.clipped,c.saved/n,c.render/1e6/n,c.batches/n,c.indices/n);
                ssRegion.next();
            }
            if (ssXfb.mode) {
                const auto& c=ssXfb.counts;
                const double n=c.frames ? c.frames : 1;
                port_log("[ss-xfb] modo=%u ruta=%u paso=%u cuadros=%u xfb=%u aptas=%u directas=%u guardadas=%u render_ms=%.3f lotes=%.1f indices=%.1f",
                         ssXfb.mode,unsigned(ssXfb.active()),ssXfb.step,c.frames,c.displays,c.eligible,
                         c.direct,c.restored,c.render/(1e6*n),c.batches/n,c.indices/n);
                ssXfb.next();
            }
            if (ssPack.mode) {
                const auto& c=ssPack.counts;
                const double n=c.frames ? c.frames : 1;
                port_log("[ss-pack24] modo=%u ruta=%u paso=%u cuadros=%u a6=%u a8=%u empaquetadas=%u render_ms=%.3f lotes=%.1f indices=%.1f",
                         ssPack.mode,unsigned(ssPack.active()),ssPack.step,c.frames,c.to6,c.from6,
                         c.packed,c.render/1e6/n,c.batches/n,c.indices/n);
                ssPack.next();
            }
            statWaits = wt;'''),
    ),
}


# La prueba de cómputo se aplica por último. Si la variante local no tiene
# alguna de estas anclas, conservar las optimizaciones previas del port.
CS_EDITS = {
    "gl_renderer.cpp": (
        ('#include "ss_mrt.h"', '#include "ss_mrt.h"\n#include "ss_cs.h"'),
        ('    ss_mrt::Pipeline ssMrt;', '    ss_mrt::Pipeline ssMrt;\n    ss_cs::Pipeline ssCs;'),
        ('    ss_mrt::trial={};', '''    ss_cs::trial={};
    const unsigned ssCsOption=ss_cs::requested();
    if (ssCsOption && !ss_copies::batches() && ssCs.init()) ss_cs::trial.mode=ssCsOption;
    if (getenv("TUNA_SS_CS"))
        port_log("[ss-cs-inicio] modo=%u prueba=%u cola=%u",ss_cs::trial.mode,
                 unsigned(ssCs.program!=0),unsigned(ss_cs::refill()));
    ss_mrt::trial={};'''),
        ('    const auto ssStart = port_host_time_ns();', '''    auto& ssTrial=ss_cs::trial;
    const int64_t ssCpuStart=ssTrial.mode ? ss_cs::cpuTime() : 0;
    const auto ssStart = port_host_time_ns();'''),
        ('    ss_mrt::Batch<Item> ssTiles;', '''    ss_mrt::Batch<Item> ssTiles;
    unsigned ssCandidates=0;
    const bool ssCompute=ssTrial.mode && ssCs.program && ssFlat && !gTunaDebugView &&
        !ssBatches && efb.width==640 && efb.height==528 && efb.color;'''),
        ('            const bool rowEnd=ssInRow && ssIndex+1==ssRow.end;', '''            if (ssCompute && !ssInRow && !cached && action==ss_copies::Write &&
                phase==ss_render::Color && ss_cs::region(it)) {
                ss_cs::Batch batch;
                CopyTex* targets[4]{};
                // Mismo formato EFB y ningún dibujo, marcador ni borrado
                // intermedio. Los destinos fríos pasan por copyTex normal.
                for (unsigned k=0;k<4 && ssIndex+k<items.size();++k) {
                    const Item& part=items[ssIndex+k];
                    if (part.type!=IT_COPY || part.copyPixFmt!=it.copyPixFmt ||
                        ssPlan.at(ssOrdinal-1+k)!=ss_copies::Write || !ss_cs::region(part)) break;
                    const auto* cp=part.copy;
                    const u32 addr=(cp[3]&ss_copies::mask)<<5;
                    if (isKeptEfbCopy(addr)) break;
                    const int w=1+(cp[2]&1023), h=1+((cp[2]>>10)&1023);
                    auto hit=copies.find(copyKey(copySlot,addr));
                    if (hit==copies.end() || hit->second.w!=w || hit->second.h!=h ||
                        hit->second.format!=GL_RGBA8 || !hit->second.fbo) {
                        if (!k) ++ssTrial.w.miss;
                        break;
                    }
                    if (!batch.add(cur->color,hit->second.tex,cp[1]&1023,
                                   cur->height-1-int((cp[1]>>10)&1023),w,h,
                                   (part.copyPixFmt&7)==0 || (cp[9]&0x78)==0x40)) break;
                    targets[k]=&hit->second;
                    if (!ssTrial.active() || (cp[9]&ss_copies::clear)) break;
                }
                ssCandidates+=batch.count;
                if (batch.count && ssTrial.active()) {
                    ssCs.dispatch(cur->color,batch);
                    for (unsigned j=0;j<batch.count;++j) targets[j]->frame=this->cur->number;
                    ssIndex+=batch.count-1;
                    ssOrdinal+=batch.count-1;
                    const Item& last=items[ssIndex];
                    // Una copia ordinaria anterior pudo omitir la restauración
                    // del EFB. El borrado original también lo vuelve a enlazar.
                    if (last.copy[9]&ss_copies::clear)
                        doCopy(last,*cur,r,false,false,false,nullptr,true);
                    else glBindFramebuffer(GL_FRAMEBUFFER,cur->fbo);
                    const auto ns=port_host_time_ns()-ssCopyStart;
                    ssTrial.w.copy+=ns;
                    ssTrial.w.outputs+=batch.count;
                    ++ssTrial.w.calls;
                    ss_copies::stats.issued+=batch.count;
                    ss_render::profile.calls[phase]+=batch.count;
                    ss_render::profile.ns[phase]+=ns;
                    ssGroupNext=nullptr;
                    ssSegment={};
                    lastProgram=lastVao=~0u;
                    gs.forget();
                    continue;
                }
            }
            const bool rowEnd=ssInRow && ssIndex+1==ssRow.end;'''),
        ('                if (trace.postFx) {', '''                if (ssCompute && !ssInRow && phase==ss_render::Color && ss_cs::region(it))
                    ssTrial.w.copy+=ns;
                if (trace.postFx) {'''),
        ('    ssMenu.finish();', '''    if (ssTrial.mode) ssTrial.finish(ssStart,ssElapsed,ssCpuStart,ssCandidates,
        ss_render::profile.draws-ssFirstDraw,this->cur->indices.size());
    ssMenu.finish();'''),
        ('    ss_vbo::Sample ssVbo;', '    ss_vbo::Sample ssVbo;\n    ss_cs::Times ssTimes;'),
        ('    bool stashMust = false;', '''    bool stashMust = false;
    int64_t ssWantedAt=0, ssStashAt=0;
    bool ssEarly=false;'''),
        ('    void requestLatest();','    bool requestLatest(bool onlyEmpty=false);'),
        ('void Renderer::Impl::requestLatest() {', 'bool Renderer::Impl::requestLatest(bool onlyEmpty) {'),
        ('''    if (wanted && wantedMust) {
        return;
    }
    bool must = false;''','''    if (wanted && (wantedMust || onlyEmpty)) return false;
    int64_t ssTime=0;
    bool must = false;'''),
        ('        must = stashMust;', '        must = stashMust;\n        ssTime=ssStashAt;'),
        ('''        if (!next) {
            return;
        }
        lastRequested = next->number;''','''        if (!next) return false;
        if (ss_cs::trial.mode) ssTime=port_host_time_ns();
        lastRequested = next->number;'''),
        ('''        stashMust = must;
        return;
    }
    wanted = std::move(next);
    wantedMust = must;
    workCv.notify_one();''','''        stashMust = must;
        ssStashAt=ssTime;
        return false;
    }
    ssWantedAt=ssTime;
    ssEarly=onlyEmpty;
    wanted = std::move(next);
    wantedMust = must;
    workCv.notify_one();
    return true;'''),
        ('''            out = spare ? std::move(spare) : std::unique_ptr<Prepared>(new Prepared());
        }''','''            out = spare ? std::move(spare) : std::unique_ptr<Prepared>(new Prepared());
            out->ssTimes={};
            out->ssTimes.request=ssWantedAt;
            out->ssTimes.early=ssEarly;
        }
        // Con el cuadro obligatorio en manos del trabajador, pedir el siguiente
        // sin esperar a otra llamada del presentador. Nunca sustituir wanted.
        if (mustBuilt && ss_cs::refill()) requestLatest(true);'''),
        ('        workerBuilder.build(std::move(frame), *out);','''        if (ss_cs::trial.mode) out->ssTimes.begin=t0;
        workerBuilder.build(std::move(frame), *out);'''),
        ('    int pickFrameBuf();','    int pickFrameBuf(ss_cs::Times& sample);'),
        ('int Renderer::Impl::pickFrameBuf() {','int Renderer::Impl::pickFrameBuf(ss_cs::Times& sample) {'),
        ('        glClientWaitSync(fence, 0, 200000000);','''        const auto start=sample.begin ? port_host_time_ns() : 0;
        const GLenum status=glClientWaitSync(fence, 0, 200000000);
        if (sample.begin) {
            sample.fence=port_host_time_ns()-start;
            sample.failed=status==GL_TIMEOUT_EXPIRED || status==GL_WAIT_FAILED;
        }'''),
        ('freshCopies, pickFrameBuf());','freshCopies, pickFrameBuf(out->ssTimes));'),
        ('        port_perf_prepare(port_host_time_ns() - t0);','''        const auto ssBuiltAt=port_host_time_ns();
        out->ssTimes.end=ssBuiltAt;
        port_perf_prepare(ssBuiltAt - t0);'''),
        ('        built = std::move(out);','''        if (out->ssTimes.begin) out->ssTimes.ready=port_host_time_ns();
        built = std::move(out);'''),
        ('        done = std::move(im.built);','''        done = std::move(im.built);
        if (done && ss_cs::trial.mode)
            ss_cs::trial.take(done->ssTimes,port_host_time_ns());'''),
    ),
    "host.cpp": (
        ('#include "ss_mrt.h"', '#include "ss_mrt.h"\n#include "ss_cs.h"'),
        ('            if (ssMrt.mode) {','            ss_cs::trial.report();\n            if (ssMrt.mode) {'),
        ('ssMrt.mode) ssPolicy.swap','ssMrt.mode || ss_cs::trial.mode) ssPolicy.swap'),
        ('ssMrt.mode) {\n                const auto& w = ssPolicy.window;', 'ssMrt.mode || ss_cs::trial.mode) {\n                const auto& w = ssPolicy.window;'),
    ),
}


def patch_present(src, work, patched):
    host = os.path.join(src, "src", "host.cpp")
    if os.path.isfile(host):
        files = {"host.cpp": _rd(host), "gl_renderer.cpp": work}
        for name, edits in PRESENT_EDITS.items():
            for old, new in edits:
                if files[name].count(old) != 1:
                    print("AVISO: PRESENTA desactivado por cambio en", name, old.splitlines()[0])
                    return work
                files[name] = files[name].replace(old, new)
        cs = files.copy()
        for name, edits in CS_EDITS.items():
            for old, new in edits:
                if cs[name].count(old) != 1:
                    print("AVISO: CS desactivado por cambio en", name, old.splitlines()[0])
                    patched["host.cpp"] = files["host.cpp"]
                    return files["gl_renderer.cpp"]
                cs[name] = cs[name].replace(old, new)
        try:
            if __package__:
                from . import actualizar_flujo
            else:
                import actualizar_flujo
            files = actualizar_flujo.patch(cs)
            if 'gx_recorder.cpp' in patched:
                try:
                    files = actualizar_flujo.sincronia.patch(
                        {**files, 'gx_recorder.cpp':patched['gx_recorder.cpp']})
                    patched['gx_recorder.cpp'] = files['gx_recorder.cpp']
                    try:
                        files = actualizar_flujo.efb_directo.patch(files)
                        try:
                            files = actualizar_flujo.salida.patch(files)
                            if 'gx_record.h' in patched:
                                try:
                                    files = actualizar_flujo.preparacion.patch(
                                        {**files, 'gx_record.h':patched['gx_record.h']})
                                    for key in ('gx_record.h', 'gx_recorder.cpp'):
                                        patched[key] = files[key]
                                    try:
                                        files = actualizar_flujo.datos.patch(files)
                                    except ValueError as exc:
                                        print("AVISO de datos del paso 9", exc)
                                except ValueError as exc:
                                    print("AVISO de preparación del paso 8", exc)
                        except ValueError as exc:
                            print("AVISO de salida del paso 7", exc)
                    except ValueError as exc:
                        print("AVISO de EFB directo del paso 6", exc)
                except ValueError as exc:
                    print("AVISO de sincronía del paso 5", exc)
        except ValueError as exc:
            print("AVISO de flujo del paso 4", exc)
            files = cs
        patched["host.cpp"] = files["host.cpp"]
        return files["gl_renderer.cpp"]
    print("AVISO: PRESENTA desactivado por falta de host.cpp")
    return work


def patch_tuna_gx_alpha(dst_rt, ws):
    """Copia tuna_gx dentro del runtime del juego con el alfa de RGB8_Z24 y lo enlaza."""
    src = os.path.join(ws, "tuna_gx")
    cmake = os.path.join(dst_rt, "cmake", "TunaGx.cmake")
    gl = os.path.join(src, "src", "gl_renderer.cpp")
    if not os.path.isfile(gl) or not os.path.isfile(cmake):
        return "sin cambiar (no hay tuna_gx o cmake/TunaGx.cmake)"
    text, ctext = _rd(gl), _rd(cmake)
    missing, work = [], text
    for old, new, what in GX_ALPHA_EDITS + GX_TEX_EDITS["gl_renderer.cpp"]:      # en orden: algunas anclas salen de cambios anteriores
        if work.count(old) != 1:
            missing.append(what)
        else:
            work = work.replace(old, new)
    targets = dict(GX_SHADER_EDITS)
    targets.update({k: v for k, v in GX_TEX_EDITS.items() if k != "gl_renderer.cpp"})
    patched = {}
    for filename, edits in targets.items():
        path = os.path.join(src, "src", filename)
        if not os.path.isfile(path):
            missing.append(filename)
            continue
        code = _rd(path)
        for old, new, what in edits:
            if code.count(old) != 1:
                missing.append(what)
            else:
                code = code.replace(old, new)
        patched[filename] = code
    if missing or not GX_CMAKE_RX.search(ctext):
        print("AVISO: tuna_gx cambió (%s); los ajustes de EFB no se aplicaron" % (", ".join(missing) or "TunaGx.cmake"))
        return "**no aplicado**: tuna_gx con otra forma (%s)" % (", ".join(missing) or "TunaGx.cmake")
    dst = os.path.join(dst_rt, "tuna_gx")
    shutil.copytree(src, dst, dirs_exist_ok=True)
    work = patch_present(src, work, patched)
    _wr(os.path.join(dst, "src", "gl_renderer.cpp"), work)
    for header in ("ss_textures.h", "ss_upload.h", "ss_efb.h", "ss_mesh.h", "ss_stream.h", "ss_render.h", "ss_copies.h", "ss_menu.h", "ss_present.h", "ss_postfx.h", "ss_record.h", "ss_z2.h", "ss_mrt.h", "ss_cs.h", "ss_flujo.h", "ss_prepara.h", "ss_datos.h", "ss_sincronia.h", "ss_efb_directo.h", "ss_vbo.h", "ss_vbo_gles.h", "ss_region.h", "ss_pack24.h", "ss_xfb.h"):
        shutil.copyfile(os.path.join(os.path.dirname(__file__), header), os.path.join(dst, "src", header))
    for filename, code in patched.items():
        _wr(os.path.join(dst, "src", filename), code)
    _wr(cmake, GX_CMAKE_RX.sub(lambda m: GX_CMAKE_NEW, ctext))
    return "copia propia en tuna_gx/: texturas GPU, alfa 1 en RGB8, RGB8 <-> RGBA6, copias Z24 por canal, OR RGB8 y niebla con Z texture"


# En la consola (KNULLI) ports/ está en exFAT/FAT: no hay enlaces duros y link() falla,
# así que el runtime no podía publicar NAND/.../setting.txt y se cerraba al arrancar
# ("Cannot persist NAND setting.txt"). Es el mismo arreglo de Tuna Galaxy 2
# (tools/galaxy2/fix_nand_settings.py): renameat2(RENAME_NOREPLACE) si link() no se puede.
NAND_PUB_INCLUDE = '#include "tuna_nand_publish.h"\n'
NAND_PUB_LINK = '        published = ::link(temporary.c_str(), path.c_str()) == 0;'
NAND_PUB_EDITS = (
    ('#pragma once\n', '#pragma once\n\n' + NAND_PUB_INCLUDE),
    ('    bool published = false;\n',
     '    std::string publishError = "check free space, permissions and filesystem support";\n'
     '    bool published = false;\n'),
    (NAND_PUB_LINK, '#if defined(__linux__) && !defined(__ANDROID__)\n'
     '        published = TunaNandSettings::PublishNoReplace(temporary.c_str(), path.c_str());\n'
     '        if (!published) publishError = std::error_code(errno, std::generic_category()).message();\n'
     '#else\n' + NAND_PUB_LINK + '\n#endif'),
    ('"Cannot persist NAND setting.txt; check NAND directory permissions";',
     '"Cannot persist NAND setting.txt (write/link/rename): " + publishError;'),
)


def patch_nand_publish(dst_rt):
    """setting.txt de la NAND sin enlaces duros (exFAT/FAT de la consola)."""
    path = os.path.join(dst_rt, "include", "nand_settings.h")
    if not os.path.isfile(path):
        return "sin cambiar (no hay include/nand_settings.h)"
    helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tuna_nand_publish.h")
    with open(helper, "rb") as fh:
        data = fh.read()
    with open(os.path.join(dst_rt, "include", "tuna_nand_publish.h"), "wb") as fh:
        fh.write(data)
    text = _rd(path)
    if NAND_PUB_INCLUDE in text:
        return "ya estaba"
    missing = [old[:40] for old, _new in NAND_PUB_EDITS if text.count(old) != 1]
    if missing:
        print("AVISO: nand_settings.h cambió; setting.txt sigue con link() (falla en exFAT)")
        return "**no aplicado**: nand_settings.h con otra forma"
    for old, new in NAND_PUB_EDITS:
        text = text.replace(old, new)
    _wr(path, text)
    return "setting.txt sin enlaces duros (link() o renameat2 sin reemplazar)"


# Dentro de Docker con emulación ARM, el file(GLOB) de CMake sobre third_party/cryptopp
# (carpeta compartida de Windows, 408 archivos) sale vacío al configurar el proyecto,
# aunque ls y un cmake -P con el mismo GLOB sí ven los 202 .cpp: "No SOURCES given to
# target: mkw_cryptopp". La lista se escribe aquí, desde WSL, con los mismos nombres.
CRYPTOPP_GLOB_RX = re.compile(r'file\(GLOB MKW_CRYPTOPP_SOURCES CONFIGURE_DEPENDS\s*\n\s*'
                              r'"\$\{CMAKE_CURRENT_LIST_DIR\}/third_party/cryptopp/\*\.cpp"\)')


def patch_cryptopp_list(dst_rt):
    """Lista fija de los .cpp de Crypto++ en lugar del GLOB (falla en Docker ARM)."""
    path = os.path.join(dst_rt, "CMakeLists.txt")
    src = os.path.join(dst_rt, "third_party", "cryptopp")
    if not os.path.isfile(path) or not os.path.isdir(src):
        return "sin cambiar (no hay CMakeLists.txt o third_party/cryptopp)"
    text = _rd(path)
    if "tuna-skyward: lista fija de Crypto++" in text:
        return "ya estaba"
    names = sorted(n for n in os.listdir(src) if n.endswith(".cpp") and os.path.isfile(os.path.join(src, n)))
    if not names or len(CRYPTOPP_GLOB_RX.findall(text)) != 1:
        print("AVISO: CMakeLists.txt cambió; Crypto++ sigue con file(GLOB) (en Docker ARM puede salir vacío)")
        return "**no aplicado**: CMakeLists.txt con otra forma"
    body = "".join('        "${CMAKE_CURRENT_LIST_DIR}/third_party/cryptopp/%s"\n' % n for n in names)
    lst = ("# tuna-skyward: lista fija de Crypto++ (el GLOB sale vacío en Docker con emulación ARM)\n"
           "    set(MKW_CRYPTOPP_SOURCES\n" + body + "    )")
    _wr(path, CRYPTOPP_GLOB_RX.sub(lambda m: lst, text))
    return "lista fija de %d .cpp (sin GLOB)" % len(names)


def patch_nand_move(dst_rt):
    """NANDMove_HLE devolvía NAND_RESULT_EXISTS si el destino existía.

    IOS reemplaza el destino del mismo tipo. En el segundo guardado de Galaxy 2
    (SaveDataBannerCreator: /tmp/banner.bin → <home>/banner.bin) el juego
    mostraba "An error occurred while accessing Wii system memory".
    """
    path = os.path.join(dst_rt, "src", "hle", "storage", "nand_api.cpp")
    if not os.path.isfile(path):
        return "sin cambiar (no hay hle/storage/nand_api.cpp)"
    text = _rd(path)
    if "tuna skyward: rename reemplaza archivos" in text:
        return "ya estaba"
    before = NAND_MOVE_OLD if text.count(NAND_MOVE_OLD) == 1 else NAND_MOVE_UNSAFE
    if text.count(before) != 1:
        raise ValueError("nand_api.cpp cambió: no se verificó el reemplazo seguro de NANDMove")
    _wr(path, text.replace(before, NAND_MOVE_NEW, 1))
    return "NANDMove reemplaza el destino como IOS"


def patch_entry(dst_rt, symbols):
    """El runtime arranca en el __start de MKW (0x800060A4); en el juego es otro."""
    path = os.path.join(dst_rt, "include", "system_bridge.h")
    start = [s for s in hle_remap.read_symbols(symbols) if s[1] == "__start"]
    if not os.path.isfile(path):
        return "sin cambiar (no hay include/system_bridge.h)"
    if len(start) != 1:
        return "NO aplicado: symbols.txt no tiene un único __start"
    text = _rd(path)
    new, n = ENTRY_RX.subn(lambda m: "%s0x%08Xu;" % (m.group(1), start[0][0]), text)
    if n != 1:
        return "NO aplicado: system_bridge.h cambió"
    _wr(path, new)
    return "__start 0x%08X (antes 0x%s)" % (start[0][0], ENTRY_RX.search(text).group(2).upper())


def sync_tree(src, dst):
    """Deja dst igual a src tocando solo los archivos distintos, para que ninja
    no recompile todo (los fragmentos traducidos incluyen encabezados del runtime)."""
    require_private_tree(dst)
    changed = 0
    seen = set()
    for dp, _, fns in os.walk(src):
        rel_dir = os.path.relpath(dp, src)
        os.makedirs(os.path.join(dst, rel_dir), exist_ok=True)
        for fn in fns:
            rel = os.path.normpath(os.path.join(rel_dir, fn))
            seen.add(rel)
            s_path, d_path = os.path.join(src, rel), os.path.join(dst, rel)
            if os.path.isfile(d_path):
                with open(s_path, "rb") as fa, open(d_path, "rb") as fb:
                    if fa.read() == fb.read():
                        continue
            shutil.copyfile(s_path, d_path)
            changed += 1
    for dp, dns, fns in os.walk(dst, topdown=False):
        for fn in fns:
            rel = os.path.normpath(os.path.relpath(os.path.join(dp, fn), dst))
            if rel not in seen:
                os.remove(os.path.join(dp, fn))
                changed += 1
        if dp != dst and not os.listdir(dp):
            os.rmdir(dp)
    return changed


# ------------------------------------------------------ propias de Skyward --
def require_private_tree(path):
    """Nunca escribir en el runtime compartido ni a través de enlaces."""
    path = os.path.abspath(path)
    name = os.path.basename(path)
    if not name.startswith("runtime-skyward-"):
        raise SystemExit("el destino debe llamarse runtime-skyward-*: %s" % path)
    p = path
    while p and p != os.path.dirname(p):
        if os.path.islink(p):
            raise SystemExit("destino con enlace simbólico: %s" % p)
        p = os.path.dirname(p)
    if os.path.isdir(path):
        for dp, dns, fns in os.walk(path):
            for fn in fns + dns:
                q = os.path.join(dp, fn)
                if os.path.islink(q) or (os.path.isfile(q) and os.stat(q).st_nlink > 1):
                    raise SystemExit("la copia del runtime no es independiente: %s" % q)


def _edit(path, old, new, what):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if new in text:
        return "ya estaba"
    if text.count(old) != 1:
        raise SystemExit("%s: forma desconocida (%s); no se cambió nada más" % (path, what))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text.replace(old, new))
    return "aplicado"


STATICR_RX = re.compile(r'const uint32_t ctor(Start|End) = MKW_GADDR\(\s*[0-9A-Fa-f]{8}\s*\);')


def patch_staticr(dst_rt):
    """system_bridge.cpp corre a mano los constructores de StaticR.rel de MKW:
    en Skyward Sword los RELs los llama su prolog (tuna_rel)."""
    path = os.path.join(dst_rt, "src", "system_bridge.cpp")
    if not os.path.isfile(path):
        return "no aplica (no hay system_bridge.cpp)"
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    new, n = STATICR_RX.subn(lambda m: "constexpr uint32_t ctor%s = 0; // tuna skyward: sin StaticR.rel" % m[1], text)
    if n == 0:
        return "no aplica"
    if n != 2:
        raise SystemExit("system_bridge.cpp: forma desconocida de los ctors de StaticR")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(new)
    return "sin ctors de StaticR.rel"


REGION = {"P": ("1u", "EUR", "RVL-001(EUR)", "LEH", "PAL", "EU"),
          "E": ("0u", "USA", "RVL-001(USA)", "LU", "NTSC", "US"),
          "J": ("0u", "JPN", "RVL-001(JPN)", "LJ", "NTSC", "JP")}


def patch_facts(dst_rt, arena, juego):
    """La fila de la región 0 (identidad de direcciones) pasa a ser tu disco."""
    if arena.get("confianza") not in ("alta", "media"):
        raise SystemExit("falta mem1ArenaLo de %s con confianza alta o media en xref.json" % juego)
    path = os.path.join(dst_rt, "include", "guest_abi", "guest_region.h")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    letter = juego[3]
    vi, area, model, code, video, reg = REGION[letter]
    gamecode = "0x%02X%02X%02X%02Xu" % tuple(ord(c) for c in juego[:4])
    row = '{"%s", \'%s\', %s, %s, 0x%su, "%s", "%s", "%s", "%s", "%s"}' % (
        juego, letter, gamecode, vi, arena["destino"], area, model, code, video, reg)
    if row in text:
        return "ya estaba"
    new, n = FACTS_PAL.subn(lambda _: row, text)
    if n != 1:
        raise SystemExit("guest_region.h cambió: no encuentro la fila de RMCP01")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(new)
    return "%s, mem1ArenaLo 0x%s (%s)" % (juego, arena["destino"], arena["confianza"])


def patch_sda(dst_rt, pid):
    """r13/r2 (kSda1Base/kSda2Base) del RuntimeConfig.h de Skyward Sword.

    compilar.sh da MKW_GENERATED_DIR=$WS/generated-<pid> y el runtime añade su
    carpeta padre ($WS) a los includes: sin esto caería en el de Mario Kart."""
    path = os.path.join(dst_rt, "game", "runtime_config_values.cpp")
    old = '#include "generated/RuntimeConfig.h"'
    new = '// tuna skyward: el RuntimeConfig.h de Skyward Sword, no el de MKW\n#include "generated-%s/RuntimeConfig.h"' % pid
    return _edit(path, old, new, "include de RuntimeConfig.h")


ROWOF_OLD = ': throw "PAL address outside guest_abi/guest_versions.inc";'
ROWOF_NEW = (': Row{{pal, pal, pal}};  // tuna skyward: fuera de las tablas de MKW = la misma dirección '
             '(Skyward Sword corre con la región de identidad)')


def patch_region_identity(dst_rt):
    """MKW_GADDR(x) y MKW_KNOWN_* validan x en COMPILACIÓN contra las tablas de
    regiones de Mario Kart (guest_versions.inc) y fallan con las direcciones de
    Skyward Sword que caen fuera ("constexpr variable 'row' must be initialized
    by a constant expression"). Skyward Sword se traduce con la región PAL de
    identidad (Address<x>() = x), así que fuera de las tablas vale x tal cual."""
    path = os.path.join(dst_rt, "include", "guest_abi", "guest_region.h")
    return _edit(path, ROWOF_OLD, ROWOF_NEW, "RowOf de guest_region.h")


WINDOW_RX = re.compile(r'(\.name = "MEM1_KAMEK_OVERLAY",\s*\.baseAddress = 0x81800000,\s*\.sizeBytes = )0x200000,')


def patch_window(dst_rt, lo, hi):
    """La región de mods de MKW (2 MiB en 0x81800000) pasa a ser la ventana de los RELs."""
    if lo != 0x81800000:
        raise SystemExit("la ventana de los RELs debe empezar en 0x81800000 (rel_slots.json dice %08X)" % lo)
    path = os.path.join(dst_rt, "src", "memory.cpp")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    want = "0x%X, // tuna skyward: ventana de los RELs" % (hi - lo)
    if want in text:
        return "ya estaba"
    new, n = WINDOW_RX.subn(lambda m: m[1] + want, text)
    if n != 1:
        raise SystemExit("memory.cpp cambió: no encuentro la región MEM1_KAMEK_OVERLAY de 2 MiB")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(new)
    return "0x81800000-0x%08X (%d MiB)" % (hi, (hi - lo) >> 20)


REL_CPP = r"""// Generado por tuna-skyward/tools/runtime/ss_runtime.py: no editar a mano.
// tuna_rel: OSLink/OSLinkFixed/OSUnlink de Skyward Sword ({juego}).
//
// Los 636 RELs ya están enlazados en direcciones fijas (rel_prelink.py) y
// traducidos dentro del main.dol. El juego los sigue cargando de rels.arc a
// su montículo; enlazar solo restaura los datos iniciales del módulo en su
// sitio, pone a cero su bss y escribe en el encabezado que cargó el juego las
// direcciones fijas (secciones, prolog, epilog, unresolved).
#include "hle_stubs.h"
#include "memory.h"
#include "ppc_runtime.h"

#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <vector>

namespace {{
struct RelSec {{ uint32_t addr, size; uint8_t index, kind; }};   // kind: 0 código, 1 datos, 2 bss
struct RelMod {{ uint32_t id, prolog, epilog, unresolved; uint16_t first, count; }};
#include "tuna_rel_{pid}.inc"

constexpr uint32_t kModuleListHead = 0x800030C8u;   // __OSModuleInfoList
constexpr uint32_t kModuleListTail = 0x800030CCu;

// El selector y el teclado comparten la escena de título. El actor de
// fondo puede estar activo aunque aún no haya empezado la partida.
std::atomic<uint32_t> g_fileSelect{{0}};
std::once_flag g_snapOnce;
std::vector<uint8_t> g_snap;   // datos de la ventana tal como los dejó el pre-enlazado

void Snapshot() {{
    std::call_once(g_snapOnce, [] {{
        const uint32_t n = kRelDataHi - kRelDataLo;
        g_snap.resize(n);
        std::memcpy(g_snap.data(), Memory::GetPointer(kRelDataLo, n), n);
    }});
}}

const RelMod* Find(uint32_t id) {{
    size_t lo = 0, hi = sizeof(kRelMods) / sizeof(kRelMods[0]);
    while (lo < hi) {{
        const size_t mid = (lo + hi) / 2;
        if (kRelMods[mid].id < id) lo = mid + 1; else hi = mid;
    }}
    return lo < sizeof(kRelMods) / sizeof(kRelMods[0]) && kRelMods[lo].id == id ? &kRelMods[lo] : nullptr;
}}

uint32_t LinkImpl(uint32_t info) {{
    if (info == 0) return 0;
    Snapshot();
    const uint32_t id = Memory::Read32(info);
    const RelMod* m = Find(id);
    if (m == nullptr) {{
        std::fprintf(stderr, "[tuna_rel] REL id %u no está en la ventana: ¿otro disco?\n", id);
        return 0;
    }}
    uint32_t table = Memory::Read32(info + 0x10);
    if (table < 0x80000000u) {{               // aún relativo al encabezado
        table += info;
        Memory::Write32(info + 0x10, table);
    }}
    for (uint16_t i = 0; i < m->count; ++i) {{
        const RelSec& s = kRelSecs[m->first + i];
        if (s.kind == 1) {{
            std::memcpy(Memory::GetPointer(s.addr, s.size), g_snap.data() + (s.addr - kRelDataLo), s.size);
        }} else if (s.kind == 2) {{
            std::memset(Memory::GetPointer(s.addr, s.size), 0, s.size);
        }}
        Memory::Write32(table + 8u * s.index, s.addr | (s.kind == 0 ? 1u : 0u));
    }}
    Memory::Write32(info + 0x34, m->prolog);
    Memory::Write32(info + 0x38, m->epilog);
    Memory::Write32(info + 0x3C, m->unresolved);
    // a la lista de módulos del OS (como OSLink)
    const uint32_t tail = Memory::Read32(kModuleListTail);
    if (tail == 0) Memory::Write32(kModuleListHead, info); else Memory::Write32(tail + 4, info);
    Memory::Write32(info + 8, tail);
    Memory::Write32(info + 4, 0);
    Memory::Write32(kModuleListTail, info);
    if (id == kFileSelectId) g_fileSelect.store(info, std::memory_order_relaxed);
    return 1;
}}

uint32_t UnlinkImpl(uint32_t info) {{
    if (info == 0) return 0;
    const uint32_t next = Memory::Read32(info + 4), prev = Memory::Read32(info + 8);
    if (next == 0) Memory::Write32(kModuleListTail, prev); else Memory::Write32(next + 8, prev);
    if (prev == 0) Memory::Write32(kModuleListHead, next); else Memory::Write32(prev + 4, next);
    uint32_t expected = info;
    g_fileSelect.compare_exchange_strong(expected, 0, std::memory_order_relaxed);
    return 1;
}}
}} // namespace

extern "C" bool TunaSS_FileSelect() {{ return g_fileSelect.load(std::memory_order_relaxed) != 0; }}

extern "C" void TunaRel_OSLink_{link_l}(CpuContext* ctx) {{ ctx->gpr[3] = LinkImpl(ctx->gpr[3]); }}
extern "C" void TunaRel_OSLinkFixed_{fixed_l}(CpuContext* ctx) {{ ctx->gpr[3] = LinkImpl(ctx->gpr[3]); }}
extern "C" void TunaRel_OSUnlink_{unlink_l}(CpuContext* ctx) {{ ctx->gpr[3] = UnlinkImpl(ctx->gpr[3]); }}

PPC_NATIVE_OVERRIDE_VOID({link}, TunaRel_OSLink_{link_l}, (CpuContext* ctx), (ctx));
PPC_NATIVE_OVERRIDE_VOID({fixed}, TunaRel_OSLinkFixed_{fixed_l}, (CpuContext* ctx), (ctx));
PPC_NATIVE_OVERRIDE_VOID({unlink}, TunaRel_OSUnlink_{unlink_l}, (CpuContext* ctx), (ctx));
"""

KIND = {"codigo": 0, "datos": 1, "bss": 2}


def write_tuna_rel(dst_rt, slots, symbols, juego, pid):
    syms = {}
    for addr, name, _size, typ in hle_remap.read_symbols(symbols):   # sin los "puerto:" dudosos
        if typ == "function" and name in ("OSLink", "OSLinkFixed", "OSUnlink"):
            if name in syms:
                raise SystemExit("%s aparece dos veces en %s" % (name, symbols))
            syms[name] = addr
    missing = [n for n in ("OSLink", "OSLinkFixed", "OSUnlink") if n not in syms]
    if missing:
        raise SystemExit("no hay dirección confirmada para %s en %s" % (", ".join(missing), symbols))
    mods = sorted(slots["modulos"], key=lambda m: m["id"])
    file_select = next((m["id"] for m in mods if m["nombre"].lower() == "d_lyt_file_select"), 0xffffffff)
    secs, rows = [], []
    for m in mods:
        first = len(secs)
        for s in m["secciones"]:
            secs.append("    {0x%su, 0x%Xu, %du, %du}," % (s["dir"], s["tam"], s["indice"], KIND[s["tipo"]]))
        rows.append("    {%du, 0x%su, 0x%su, 0x%su, %du, %du}, // %s" % (
            m["id"], m["prolog"], m["epilog"], m["unresolved"], first, len(secs) - first, m["nombre"]))
    inc = ["// Generado de rel_slots.json (tu disco %s): no se sube a GitHub." % juego,
           "constexpr uint32_t kRelDataLo = 0x%su;" % slots["codigo_hasta"],
           "constexpr uint32_t kRelDataHi = 0x%su;" % slots["datos_hasta"],
           "constexpr uint32_t kFileSelectId = %du;" % file_select,
           "const RelSec kRelSecs[] = {"] + secs + ["};", "const RelMod kRelMods[] = {"] + rows + ["};"]
    hdir = os.path.join(dst_rt, "src", "hle", "os")
    with open(os.path.join(hdir, "tuna_rel_%s.inc" % pid), "w", encoding="utf-8") as fh:
        fh.write("\n".join(inc) + "\n")
    cpp = REL_CPP.format(juego=juego, pid=pid,
                         link="%08X" % syms["OSLink"], fixed="%08X" % syms["OSLinkFixed"],
                         unlink="%08X" % syms["OSUnlink"], link_l="%08x" % syms["OSLink"],
                         fixed_l="%08x" % syms["OSLinkFixed"], unlink_l="%08x" % syms["OSUnlink"])
    with open(os.path.join(hdir, "tuna_rel_%s.cpp" % pid), "w", encoding="utf-8") as fh:
        fh.write(cpp)
    return syms, len(mods)


SS_CPP = r"""// Generado por tuna-skyward/tools/runtime/ss_runtime.py: no editar a mano.
// Sustituciones propias de Skyward Sword ({juego}).
//
// Al arrancar, main() llama a Mpls::tryLaunchMovie: si SCGetMplsMoviePlay()
// dice que la consola nunca vio el video de Wii MotionPlus, el juego hace
// OSExecl("/sys/mpls_movie/player.dol"). Eso apaga los dispositivos y espera
// a que lo haga IOS, que aquí no existe: el hilo del juego se queda girando
// en __OSShutdownDevices para siempre. El lanzador gestiona la ayuda manual con el código 86.
#include "hle_stubs.h"
#include "memory.h"
#include "ppc_runtime.h"

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>

namespace {{
[[maybe_unused]] std::string GuestString(uint32_t addr) {{
    std::string out;
    if (addr < 0x80000000u) return out;
    for (uint32_t i = 0; i < 256; ++i) {{
        const auto* ptr = Memory::GetPointer(addr + i, 1);
        if (!ptr) return {{}};
        const char c = static_cast<char>(*ptr);
        if (c == 0) return out;
        out.push_back(c);
    }}
    return {{}};  // cadena sin terminador
}}
}} // namespace

{funcs}
"""

# Los valores son los de SC, no los de la tabla de idiomas de GameCube.
# SOUP01 usa los archivos de idioma del disco extraído por el jugador.
LANG_CPP = r"""
#include <cstring>
namespace {
[[maybe_unused]] unsigned TunaSSLanguage() {
    static const unsigned lang=[] {
        const char* option=std::getenv("TUNA_SS_IDIOMA");
        const bool en=option && (!std::strcmp(option,"en") || !std::strcmp(option,"EN"));
        if (option && *option && !en && std::strcmp(option,"es") && std::strcmp(option,"ES"))
            std::fprintf(stderr,"[ss-lang] idioma desconocido, usando es\n");
        std::fprintf(stderr,"[ss-lang] idioma=%s SC=%u\n",en ? "en":"es",en ? 1u:4u);
        return en ? 1u:4u;
    }();
    return lang;
}
}
"""
LANG_TARGETS = ("SCGetLanguage", "getCurrentLanguage__Fv", "getCurrentLanguage2__Fv", "getCurrentLanguage1__Fv")


def language_target(symbols):
    known = ss_addresses(symbols, set(LANG_TARGETS))
    return next((name for name in LANG_TARGETS if name in known), None)


SS_FUNCS = {
    # nombre en symbols.txt: (función nativa, cuerpo)
    "SCGetMplsMoviePlay": ("TunaSS_SCGetMplsMoviePlay",
                           "ctx->gpr[3] = 1;   // el video de MotionPlus ya se vio"),
    "tryLaunchMovie__4MplsFv": ("TunaSS_MplsTryLaunchMovie",
                                "(void)ctx;\n    std::fprintf(stderr, \"[tuna-ss] Mpls::tryLaunchMovie: sin video de "
                                "MotionPlus, sigue el arranque\\n\");"),
    # El menú ya se fundió a negro y no espera que vuelva la llamada.
    # Mismo cierre sin destructores que TunaEvents_ExitNow, con código propio.
    "forceLaunchMovie__4MplsFv": ("TunaSS_MplsForceLaunchMovie",
                                  "(void)ctx;\n    std::fprintf(stderr, \"[tuna-ss] ayuda MotionPlus solicitada (86)\\n\");\n"
                                  "    std::fflush(stderr);\n    std::_Exit(86);"),
    "OSExecl": ("TunaSS_OSExecl",
                "std::fprintf(stderr, \"[tuna-ss] OSExecl(\\\"%s\\\"): el port no puede arrancar otro programa; "
                "se cierra en vez de quedarse colgado\\n\", GuestString(ctx->gpr[3]).c_str());\n"
                "    std::fflush(stderr);\n    std::_Exit(3);"),
}


# Al arrancar, dDyl copia rels.arc del disco a la NAND (/tmp/rels.arc) en trozos con
# DVDReadAsyncPrio + NANDWriteAsync y espera a que terminen. Las lecturas "asíncronas"
# del runtime llaman al callback antes de volver, el juego pisa después el estado con
# "pendiente" y el hilo de carga se duerme para siempre: pantalla negra. Aquí la copia
# se hace de una vez en el host.
RELS_CPP = r"""
// ---------------------------------------------------------------------------
// rels.arc a la NAND sin lecturas asíncronas (dDyl, al arrancar).
// ---------------------------------------------------------------------------
#include <filesystem>
#include <fstream>
#include <system_error>
#include <unistd.h>

const std::filesystem::path& GetNandBasePath();
extern "C" const char* DVDResolveHostPathForTest(const char* dvdPath);

namespace {
[[maybe_unused]] bool TunaSSCopyDiscToNand(const std::string& disc, const std::string& nand) {
    const char* resolved = DVDResolveHostPathForTest(disc.c_str());
    if (resolved == nullptr || *resolved == 0) {
        std::fprintf(stderr, "[tuna-ss] %s no está en el disco\n", disc.c_str());
        return false;
    }
    namespace fs = std::filesystem;
    const fs::path src(resolved);
    const auto relative = fs::path(nand).relative_path();
    if (relative.empty() || !relative.has_filename()) return false;
    std::error_code ec;
    fs::path dst = GetNandBasePath();
    if (dst.empty()) return false;
    for (const auto& part : relative) {
        if (part == ".." || part == ".") return false;
        dst /= part;
        if (fs::is_symlink(dst, ec) || (ec && ec != std::errc::no_such_file_or_directory)) return false;
    }
    const auto size = fs::file_size(src, ec);
    if (ec || !size || !fs::is_regular_file(src, ec)) {
        std::fprintf(stderr, "[tuna-ss] origen ausente o vacío: %s\n", disc.c_str());
        return false;
    }
    fs::create_directories(dst.parent_path(), ec);
    if (ec) return false;
    // Crear el temporal junto al destino: solo publicar tras copiar, cerrar
    // y comprobar el tamaño. Una interrupción conserva la copia anterior.
    std::string tmp = dst.string() + ".tuna-XXXXXX";
    const int fd = ::mkstemp(tmp.data());
    if (fd < 0) {
        std::fprintf(stderr, "[tuna-ss] no puedo crear el temporal de %s\n", nand.c_str());
        return false;
    }
    std::ifstream in(src, std::ios::binary);
    std::FILE* out = ::fdopen(fd, "wb");
    if (!out) ::close(fd);
    bool ok = in && out;
    std::string buf(65536, '\0');
    for (uintmax_t remaining = size; ok && remaining; ) {
        const auto n = remaining > buf.size() ? buf.size() : static_cast<size_t>(remaining);
        ok = in.read(buf.data(), n) && std::fwrite(buf.data(), 1, n, out) == n;
        remaining -= n;
    }
    const char zeros[32]{};
    const auto pad = (32 - size % 32) % 32;
    if (ok && pad) ok = std::fwrite(zeros, 1, pad, out) == pad;
    if (out && std::fclose(out) != 0) ok = false;
    if (ok && fs::file_size(tmp, ec) == size + pad && !ec) {
        fs::rename(tmp, dst, ec);
        ok = !ec;
    } else {
        ok = false;
    }
    if (!ok) {
        fs::remove(tmp, ec);
        std::fprintf(stderr, "[tuna-ss] falló la copia de %s a %s\n", disc.c_str(), nand.c_str());
        return false;
    }
    fs::remove(dst.string() + ".nandsafe.tmp", ec);
    std::fprintf(stderr, "[tuna-ss] %s -> NAND %s (%llu KB) de una vez\n", disc.c_str(), nand.c_str(),
                 static_cast<unsigned long long>(size / 1024));
    return true;
}
} // namespace
"""

SS_FUNCS.update(ss_input.FUNCS)
# Al final de cada cuadro d3d::fn_80017500 pregunta la profundidad de varios puntos de
# la pantalla con GXPeekZ, que lee el EFB por memoria (0xC8400000 | y << 12 | x << 2).
# El runtime no tiene esa ventana: cada lectura reserva 64 KB de ceros y vuelca el
# estado de la CPU en el registro (y una Z de 0 dice "todo tapado"). Aquí responde
# "nada delante" (0xFFFFFF, el fondo), lo mismo que el peekZ de Tuna GX.
SS_FUNCS["GXPeekZ"] = ("TunaSS_GXPeekZ",
                       "if (ctx->gpr[5] >= 0x80000000u) Memory::Write32(ctx->gpr[5], 0x00FFFFFFu);")
SS_FUNCS["fn_80053240"] = ("TunaSS_CopyRelsArcToNand",
                           "const std::string disc = GuestString(ctx->gpr[3]), nand = GuestString(ctx->gpr[4]);\n"
                           "    ctx->gpr[3] = TunaSSCopyDiscToNand(disc, nand) ? 1u : 0u;")


def ss_addresses(symbols, names):
    """{nombre: dirección} de los nombres con una única dirección confirmada."""
    found = {}
    for addr, name, _size, typ in hle_remap.read_symbols(symbols):
        if typ == "function" and name in names:
            found.setdefault(name, []).append(addr)
    return {n: a[0] for n, a in found.items() if len(a) == 1}


def turn_off(root, addrs):
    """Apaga las sustituciones heredadas en esas direcciones. -> [(archivo, nombre)]"""
    out = []
    for dp, _, fns in os.walk(root):
        for fn in fns:
            if not fn.endswith((".cpp", ".cc", ".h", ".inc")):
                continue
            path = os.path.join(dp, fn)
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            if "#define PPC_NATIVE_OVERRIDE" in text:
                continue
            hit = []

            def sub(m):
                if int(m.group("addr"), 16) not in addrs:
                    return m.group(0)
                hit.append(m.group("name"))
                return "%s%s%s%s%s" % (OFF[m.group("macro")], m.group("sp"), m.group("ox") or "",
                                       m.group("addr"), m.group("rest"))

            new = RX.sub(sub, text)
            if hit:
                if "#define TUNA_SS_OFF_OVERRIDE" not in new:
                    new = OFF_DEFS + new
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(new)
                out += [(os.path.relpath(path, root).replace("\\", "/"), n) for n in hit]
    return out


def write_ss_hle(dst_rt, symbols, juego, pid, taken):
    """tuna_ss_<pid>.cpp: sustituciones propias del juego. Devuelve [(nombre, dir o motivo)]."""
    found = {}
    for addr, name, _size, typ in hle_remap.read_symbols(symbols):   # sin los "puerto:" dudosos
        if typ == "function" and (name in SS_FUNCS or name in LANG_TARGETS):
            found.setdefault(name, []).append(addr)
    funcs, regs, rep = [], [], []
    overrides = dict(SS_FUNCS)
    lang = next((name for name in LANG_TARGETS if len(found.get(name, [])) == 1), None)
    if lang:
        overrides[lang] = ("TunaSS_Idioma", "ctx->gpr[3] = TunaSSLanguage();")
    for name, (native, body) in overrides.items():
        addrs = found.get(name, [])
        if len(addrs) != 1:
            rep.append((name, "sin dirección confirmada" if not addrs else "aparece %d veces" % len(addrs)))
            continue
        if addrs[0] in taken:
            rep.append((name, "ya la sustituye %s" % ", ".join(taken[addrs[0]])))
            continue
        funcs.append('extern "C" void %s_%08x(CpuContext* ctx) {\n    %s\n}' % (native, addrs[0], body))
        regs.append("PPC_NATIVE_OVERRIDE_VOID(%08X, %s_%08x, (CpuContext* ctx), (ctx));" % (addrs[0], native, addrs[0]))
        rep.append((name, "%08X" % addrs[0]))
    with open(os.path.join(dst_rt, "src", "hle", "os", "tuna_ss_%s.cpp" % pid), "w", encoding="utf-8") as fh:
        head = SS_CPP.split("{funcs}")[0].replace("{{", "{").replace("}}", "}").replace("{juego}", juego)
        fh.write(head + LANG_CPP + ss_input.CPP + RELS_CPP + "\n" + "\n\n".join(funcs) + "\n\n" + "\n".join(regs) + "\n")
    return rep


def point_project(ws, pid):
    yml = os.path.join(ws, "projects", pid, "recomp.yml")
    if not os.path.isfile(yml):
        return False
    with open(yml, encoding="utf-8") as fh:
        s = fh.read()
    s = re.sub(r'native_registration_root: .*', 'native_registration_root: runtime-%s/src' % pid, s)
    s = re.sub(r'native_abi_directories: .*', 'native_abi_directories:\n    - runtime-%s/src/hle/gx_tuna' % pid, s)
    with open(yml, "w", encoding="utf-8") as fh:
        fh.write(s)
    return True


def taken_addresses(root):
    rx = re.compile(r'(?:PPC_NATIVE_OVERRIDE(?:_VOID)?\(\s*|REGISTER_NATIVE_(?:FUNCTION(?:_AS)?|WRAPPER_AS|REPLACEMENT_AS)\(\s*0x)([0-9A-Fa-f]{8})')
    out = {}
    for dp, _, fns in os.walk(root):
        for fn in fns:
            if fn.endswith((".cpp", ".cc", ".h", ".inc")):
                p = os.path.join(dp, fn)
                with open(p, encoding="utf-8", errors="replace") as fh:
                    for a in rx.findall(fh.read()):
                        out.setdefault(int(a, 16), []).append(os.path.relpath(p, root))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--symbols", required=True, help="config/SOUP01/symbols.txt")
    ap.add_argument("--xref", required=True, help="config/SOUP01/xref.json (xref_gaddr.py)")
    ap.add_argument("--mkw-symbols", required=True, help="third_party/mkw/config/RMCP01/symbols.txt")
    ap.add_argument("--slots", required=True, help="rel_slots.json de rel_prelink.py")
    ap.add_argument("--juego", default="SOUP01")
    ap.add_argument("--estricto", action="store_true", help="no publicar una copia con parches esenciales pendientes")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"SOU[PEJ]01", a.juego):
        ap.error("identificador de disco no válido: %s" % a.juego)
    pid = "skyward-%s" % a.juego.lower()
    src_rt = os.path.join(a.workspace, "runtime")
    final_rt = os.path.join(a.workspace, "runtime-%s" % pid)
    dst_rt = final_rt + ".nuevo"
    require_private_tree(final_rt)
    require_private_tree(dst_rt)
    if not os.path.isdir(os.path.join(src_rt, "src")):
        raise SystemExit("%s: no hay runtime/src (¿corriste fetch_sources.sh de Tuna Kart?)" % src_rt)
    with open(a.slots, encoding="utf-8") as fh:
        slots = json.load(fh)
    with open(a.xref, encoding="utf-8") as fh:
        xref = json.load(fh)
    if os.path.isdir(dst_rt):
        shutil.rmtree(dst_rt)
    shutil.copytree(src_rt, dst_rt)
    root = os.path.join(dst_rt, "src")
    staticr = patch_staticr(dst_rt)
    regs, gaddrs = hle_remap.scan_runtime(root, include_public=True)
    index = hle_remap.load_symbols(a.symbols)
    mkw = hle_remap.MkwNames(a.mkw_symbols)
    hle_remap.remap(regs, index, mkw)
    hle_remap.remap_gaddr(gaddrs, index, mkw)
    decision = plan(regs, xref.get("__funciones_por_bytes__"))
    gmap = {(g["file"], g["pal"]): g["destino"] for g in gaddrs if g.get("clase") == "único"}
    for g in gaddrs:
        x = xref.get("%08X" % g["pal"], {})
        if g.get("clase") not in ("único", "MKW") and x.get("confianza") in ("alta", "media"):
            g["clase"], g["destino"] = "único", int(x["destino"], 16)
            g["mkw"] = (g.get("mkw") or "") + " (referencias: %s)" % x["confianza"]
            gmap[(g["file"], g["pal"])] = g["destino"]
        elif x.get("clase", "").startswith("MKW"):
            g["clase"] = x["clase"]
    log = []
    for base in (root, os.path.join(dst_rt, "include")):
        for dp, _, fns in os.walk(base):
            for fn in fns:
                if fn.endswith((".cpp", ".cc", ".h", ".inc")):
                    p = os.path.join(dp, fn)
                    rewrite_file(p, os.path.relpath(p, root).replace("\\", "/"), decision, log, gmap)
    moved = [x for x in log if x[0] == "mover"]
    off = [x for x in log if x[0] == "apagar"]
    gmoved = [x for x in log if x[0] == "gaddr"]
    guest = remap_guest_refs(root, moved, index, mkw, xref.get("__funciones_por_bytes__"))
    facts = patch_facts(dst_rt, xref.get("ARENA_LO", {}), a.juego)
    identity = patch_region_identity(dst_rt)
    entry = patch_entry(dst_rt, a.symbols)
    ios = patch_ios(dst_rt)
    sda = patch_sda(dst_rt, pid)
    window = patch_window(dst_rt, int(slots["ventana"][0], 16), int(slots["ventana"][1], 16))
    gxm2 = patch_gx_mem2(dst_rt)
    nmove = patch_nand_move(dst_rt)
    gxalpha = patch_tuna_gx_alpha(dst_rt, a.workspace)
    nandpub = patch_nand_publish(dst_rt)
    cryptopp = patch_cryptopp_list(dst_rt)
    if a.estricto:
        required = {"entrada": entry, "IOS": ios, "MEM2": gxm2, "Tuna GX": gxalpha,
                    "NANDMove": nmove, "NAND": nandpub, "Crypto++": cryptopp}
        failed = [f"{k}: {v}" for k, v in required.items()
                  if v.startswith(("NO aplicado", "**no aplicado**", "sin cambiar"))]
        if failed:
            raise SystemExit("Runtime anterior intacto. Parches pendientes:\n" + "\n".join(failed))
    pad = ss_input.patch_pad(dst_rt)
    lang = language_target(a.symbols)
    replace = set(ss_input.REPLACES)
    if lang:
        replace.add(lang)
    inherited = turn_off(root, set(ss_addresses(a.symbols, replace).values()))
    taken = taken_addresses(root)
    rel_syms, nmods = write_tuna_rel(dst_rt, slots, a.symbols, a.juego, pid)
    clash = {n: taken[v] for n, v in rel_syms.items() if v in taken}
    if clash:
        raise SystemExit("tuna_rel choca con sustituciones que ya existen: %s" % clash)
    ss_hle = write_ss_hle(dst_rt, a.symbols, a.juego, pid, taken)
    if not any(n == lang and re.fullmatch("[0-9A-F]{8}", v) for n,v in ss_hle):
        note = "Falta un símbolo de idioma confirmado en " + str(a.symbols)
        if a.estricto:
            raise SystemExit(note + ". Runtime anterior intacto.")
        print("AVISO: " + note)
    if not any(n in ("tryLaunchMovie__4MplsFv", "SCGetMplsMoviePlay") and v[:1].isdigit() for n, v in ss_hle):
        if a.estricto:
            raise SystemExit("Falta la sustitución de arranque de MotionPlus. Runtime anterior intacto.")
        print("AVISO: ni Mpls::tryLaunchMovie ni SCGetMplsMoviePlay tienen sustitución: el arranque "
              "se colgará en OSExecl (video de MotionPlus)")
    if not any(n == "forceLaunchMovie__4MplsFv" and v[:1].isdigit() for n, v in ss_hle):
        print("AVISO: sin dirección confirmada del video manual de MotionPlus. No se modifica ninguna dirección dudosa.")
    pending = [g for g in gaddrs if not hle_remap.MKW_ONLY.search(g["file"]) and g.get("clase") != "único"]
    real = [g for g in pending if not g.get("clase", "").startswith("MKW")]
    md = ["# runtime-%s: WiiCompiled llevado a Skyward Sword (%s)" % (pid, a.juego), "",
          "Generado por `tuna-skyward/tools/runtime/ss_runtime.py`. No editar a mano: se rehace.", "",
          "| | |", "|---|---|",
          "| sustituciones movidas a tu disco | %d |" % len(moved),
          "| sustituciones apagadas (corre el código del juego) | %d |" % len(off),
          "| `MKW_GADDR` movidos | %d |" % len(gmoved),
          "| `MKW_GADDR` pendientes (con dirección de MKW) | %d |" % len(real),
          "| datos de arranque (kFacts) | %s |" % facts,
          "| direcciones fuera de las tablas de MKW | %s |" % identity,
          "| punto de entrada | %s |" % entry,
          "| IOS del apploader | %s |" % ios,
          "| r13/r2 | %s |" % sda,
          "| ventana de los RELs | %s |" % window,
          "| MEM2 de Tuna GX | %s |" % gxm2,
          "| NANDMove | %s |" % nmove,
          "| alfa del EFB en RGB8_Z24 (Tuna GX) | %s |" % gxalpha,
          "| NAND en exFAT (setting.txt de la consola) | %s |" % nandpub,
          "| Crypto++ en Docker ARM (CMakeLists.txt) | %s |" % cryptopp,
          "| StaticR.rel de MKW | %s |" % staticr,
          "| tuna_rel | %d módulos; OSLink %08X, OSLinkFixed %08X, OSUnlink %08X |" % (
              nmods, rel_syms["OSLink"], rel_syms["OSLinkFixed"], rel_syms["OSUnlink"]),
          "| tuna_ss (video de MotionPlus, OSExecl, Wii Remote virtual, rels.arc a la NAND, GXPeekZ) | %s |" % "; ".join("%s %s" % x for x in ss_hle),
          "| Wii Remote virtual: instantánea en pad.cpp | %s |" % pad,
          "| heredadas de MKW apagadas por el Wii Remote virtual | %s |" % (
              ", ".join("`%s` (%s)" % (n, f) for f, n in inherited) or "ninguna"), "",
          "## Movidas", "", "| Archivo | MKW PAL | Skyward Sword | Función |", "|---|---|---|---|"]
    md += ["| `%s` | %08X | %08X | `%s` |" % (f, p, n, nm) for _, f, p, n, nm in moved]
    md += ["", "## Apagadas", "", "| Archivo | MKW PAL | Motivo | Función |", "|---|---|---|---|"]
    md += ["| `%s` | %08X | %s | `%s` |" % (f, p, why, nm) for _, f, p, why, nm in off]
    md += ["", "## Llamadas directas del runtime y catálogo de nativas", "",
           "| Archivo | Macro | MKW PAL | Skyward Sword | Cómo |", "|---|---|---|---|---|"]
    md += ["| `%s` | `%s` | %08X | %s | %s |" % (f, mac, p, ("%08X" % t) if t is not None else
           ("**quitada**" if mac.startswith("MKW_KNOWN") else "**pendiente**"), how)
           for f, mac, p, t, how in guest]
    md += ["", "## MKW_GADDR pendientes", "",
           "Siguen con la dirección de Mario Kart Wii: si el juego pasa por ahí, leerá o escribirá donde no debe.", "",
           "| Archivo | MKW PAL | Símbolo MKW | Motivo | Contexto |", "|---|---|---|---|---|"]
    md += ["| `%s` | %08X | `%s` | %s | `%s` |" % (g["file"], g["pal"], g.get("mkw", ""), g.get("clase", ""),
                                                g["context"]) for g in real]
    md += ["", "## MKW_GADDR movidos", "", "| Archivo | MKW PAL | Skyward Sword |", "|---|---|---|"]
    md += ["| `%s` | %08X | %08X |" % (f, p, n) for _, f, p, n, _ in gmoved]
    with open(os.path.join(dst_rt, "PORT.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    changed = sync_tree(dst_rt, final_rt)
    shutil.rmtree(dst_rt)
    pointed = point_project(a.workspace, pid)
    gp = [g for g in guest if g[3] is None and g[1].startswith("MKW_GUEST")]
    print("runtime-%s: %d movidas, %d apagadas, %d MKW_GADDR movidos, %d pendientes"
          % (pid, len(moved), len(off), len(gmoved), len(real)))
    print("llamadas directas: %d llevadas, %d sin dirección" % (
        sum(1 for g in guest if g[1].startswith("MKW_GUEST") and g[3] is not None), len(gp)))
    for k, v in (("kFacts", facts), ("región de identidad", identity), ("entrada", entry), ("r13/r2", sda), ("ventana", window),
                 ("IOS", ios), ("MEM2 GX", gxm2), ("NANDMove", nmove), ("StaticR", staticr),
                 ("alfa del EFB", gxalpha), ("NAND exFAT", nandpub), ("Crypto++", cryptopp)):
        print("%s: %s" % (k, v))
    print("tuna_rel: %d módulos" % nmods)
    print("tuna_ss: %s" % "; ".join("%s %s" % x for x in ss_hle))
    print("Wii Remote virtual: pad.cpp %s; heredadas apagadas: %s" % (pad, ", ".join(n for _, n in inherited) or "ninguna"))
    print("archivos cambiados: %d; informe: %s" % (changed, os.path.join(final_rt, "PORT.md")))
    print("recomp.yml de %s %s" % (pid, "apunta a la copia" if pointed else "NO encontrado (corre traducir.sh)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
