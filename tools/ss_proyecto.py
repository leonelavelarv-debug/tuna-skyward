#!/usr/bin/env python3
"""Fase 1: arma el proyecto del traductor de WiiCompiled para Skyward Sword.

  ss_proyecto.py --prelink /mnt/c/juegos/SOUP01/tuna --config config/SOUP01 \\
      --ws /mnt/c/tuna-kart/third_party/wiicompiled-tuna [--juego SOUP01]

Usa la copia de WiiCompiled de Tuna Kart (su traductor), pero en un proyecto y
unas carpetas propias, sin tocar lo de Mario Kart:

  <ws>/Assets/skyward/<juego>/main_rels.dol     el DOL con los RELs pre-enlazados
  <ws>/projects/skyward-<juego>/recomp.yml       el proyecto
  <ws>/projects/skyward-<juego>/MAP.txt          funciones del DOL (portadas) + RELs
  <ws>/projects/skyward-<juego>/native/          sustituciones nativas (vacía en la fase 1)
  <ws>/generated-skyward-<juego>/                lo que genera el traductor

Lo que sale de aquí deriva de TU disco: no se sube a GitHub.

Detalles:
* memory.size = 0x02400000: la RAM de la Wii más la ventana de los RELs
  (0x81800000-0x82400000, ver rel_prelink.py).
* sda_base/sda2_base (r13/r2) se leen de los lis/ori de __init_registers.
* Los "thunks" de CodeWarrior (_savegpr_14.._restfpr_31) son etiquetas, no
  funciones, en el decomp. El traductor los reconoce por nombre
  (_save_gpr_N, _rest_gpr_N, _save_fpr_N, _rest_fpr_N): aquí se calculan a
  partir de __save_gpr y compañía y se comprueban instrucción por instrucción
  en tu DOL (stw/lwz/stfd/lfd rN, x(r11)).
* Huecos: una función que el puerto de símbolos no pudo ubicar en tu disco
  (cambia en la versión PAL) no está en symbols.txt. Si solo se llega a ella
  por un puntero (una vtable), el traductor no la encuentra y el juego se
  para con "not translated". Por eso, detrás de cada función cuyo final está
  comprobado (acaba en blr/bctr/b/rfi/trap), el código que sigue hasta la
  siguiente función conocida se añade al MAP como función (tuna_hueco_XXXXXXXX),
  y dentro del hueco también cada inicio alineado a 16 tras un final y relleno
  de ceros o un prólogo (stwu r1 / mflr r0). Además, en todo el código, cada
  final seguido de ceros y de código alineado a 16 es un inicio de función
  (aunque el puerto haya estirado la función anterior y la tape). Y cada
  destino de un puntero en los datos (vtables) que cae fuera de las funciones
  confirmadas, tras un final o relleno, también; las tablas de saltos de los
  switch (lis/addi + lwzx + mtctr + bctr) no cuentan. Vale para el DOL y los RELs.
* La fase 1 no lleva sustituciones nativas: el traductor dirá qué funciones
  tienen instrucciones que no sabe traducir (las del SDK que Tuna hará en
  nativo). `ss_informe_traduccion.py` lo resume.
"""
import argparse
import bisect
import hashlib
import json
import os
import re
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rel_prelink  # noqa: E402

SYM = re.compile(r'^(\S+) = (\.\w+):0x([0-9A-Fa-f]+); // type:function size:0x([0-9A-Fa-f]+)(.*)$')
PUERTO = re.compile(r'puerto:(\w+)')
REL_WINDOW_END = 0x82400000
# familia del traductor -> (función de CodeWarrior, opcode, ¿coma flotante?)
THUNKS = {
    "_save_fpr_": ("__save_fpr", 54),     # stfd fN, d(r11)
    "_rest_fpr_": ("__restore_fpr", 50),  # lfd  fN, d(r11)
    "_save_gpr_": ("__save_gpr", 36),     # stw  rN, d(r11)
    "_rest_gpr_": ("__restore_gpr", 32),  # lwz  rN, d(r11)
}


class ProyectoError(Exception):
    pass


def _lines(path):
    with open(path, encoding="utf-8") as fh:
        return fh.readlines()


class Image:
    """Lectura de palabras del DOL por dirección."""

    def __init__(self, dol_bytes):
        self.dol = rel_prelink.Dol(dol_bytes)
        self.data = dol_bytes

    def word(self, addr):
        d = self.dol
        for i in range(18):
            if d.sizes[i] and d.addrs[i] <= addr < d.addrs[i] + d.sizes[i] - 3:
                return struct.unpack_from(">I", self.data, d.offs[i] + addr - d.addrs[i])[0]
        return None

    def text_segments(self):
        d = self.dol
        return [(d.addrs[i], d.sizes[i]) for i in range(7) if d.sizes[i]]


def read_symbols(path):
    out = []
    for line in _lines(path):
        m = SYM.match(line)
        if m:
            out.append((int(m[3], 16), int(m[4], 16), m[1]))
    return out


def read_funcs(path):
    """[(addr, size, estado)] con el estado del puerto ("confirmada" si no lleva etiqueta)."""
    out = []
    for line in _lines(path):
        m = SYM.match(line)
        if m:
            t = PUERTO.search(m[5] or "")
            out.append((int(m[3], 16), int(m[4], 16), t[1] if t else "confirmada"))
    return out


def rel_funcs(config, slots_path):
    """Funciones de los RELs con dirección fija y tamaño: rel_slots.json + config/<juego>/rels/."""
    if not os.path.isfile(slots_path):
        return []
    with open(slots_path, encoding="utf-8") as fh:
        slots = json.load(fh)
    out = []
    for m in slots.get("modulos", []):
        cfg_rel = os.path.join(config, "rels", m["nombre"])
        sp, sy = os.path.join(cfg_rel, "splits.txt"), os.path.join(cfg_rel, "symbols.txt")
        if not (os.path.isfile(sp) and os.path.isfile(sy)):
            continue
        names = []
        for line in _lines(sp):
            mm = re.match(r'\s+(\.\w+)\s+type:', line)
            if mm:
                names.append(mm[1])
            elif names and line.strip() and not line[0].isspace():
                break
        secs = sorted(m["secciones"], key=lambda x: x["indice"])
        if len(secs) != len(names):
            continue
        code = {n: int(x["dir"], 16) for n, x in zip(names, secs) if x["tipo"] == "codigo"}
        for line in _lines(sy):
            mm = SYM.match(line)
            if mm and mm[2] in code:
                t = PUERTO.search(mm[5] or "")
                out.append((code[mm[2]] + int(mm[3], 16), int(mm[4], 16), t[1] if t else "confirmada"))
    return out


def is_terminator(w):
    return (w in (0x4E800020, 0x4E800420, 0x4C000064, 0x7FE00008)
            or (w >> 26 == 18 and w & 1 == 0))                     # b / ba sin enlace


def is_prologue(w):
    return w >> 16 == 0x9421 or w == 0x7C0802A6                    # stwu r1,-n(r1) / mflr r0


def fill_gaps(img, funcs, known):
    """Inicios de función en el código que sigue a una función con final comprobado
    y que ninguna función conocida cubre. -> [dirección]"""
    segs = img.text_segments()

    def seg_of(a):
        for sa, sz in segs:
            if sa <= a < sa + sz:
                return sa, sa + sz
        return None

    starts = sorted(set(a for a, _, _ in funcs) | set(known))
    found = set()
    for a, size, st in sorted(funcs):
        if st == "dudosa" or size < 4 or a % 4:
            continue
        end = a + size
        seg = seg_of(a)
        if seg is None or end > seg[1]:
            continue
        k = bisect.bisect_right(starts, a)
        if k < len(starts) and starts[k] < end:                     # otra función empieza dentro
            continue
        last = img.word(end - 4)
        if last is None or not is_terminator(last):
            continue
        nxt = min(starts[k] if k < len(starts) else seg[1], seg[1])
        p = end
        while p < nxt and img.word(p) == 0:
            p += 4
        if p >= nxt:
            continue
        found.add(p)
        q = p
        while q < nxt:
            w = img.word(q)
            q += 4
            if w is None or not is_terminator(w):
                continue
            j, pad = q, False
            while j < nxt and img.word(j) == 0:
                j, pad = j + 4, True
            if j < nxt and j % 16 == 0 and (pad or is_prologue(img.word(j))):
                found.add(j)
    found |= padding_starts(img)
    found |= pointer_starts(img, funcs)
    return sorted(found - set(known))


def _text_words(img):
    d = img.dol
    for i in range(7):
        if d.sizes[i]:
            n = d.sizes[i] // 4
            yield d.addrs[i], struct.unpack_from(">%dI" % n, img.data, d.offs[i])


def jump_table_slots(img):
    """Direcciones de datos que son entradas de tablas de saltos de un switch
    (lis/addi rA -> lwzx rD,rA,rI -> mtctr rD -> bctr), para no confundirlas
    con punteros de vtable."""
    slots = set()
    for base, words in _text_words(img):
        n = len(words)
        for k, w in enumerate(words):
            if w >> 26 != 31 or (w >> 1) & 0x3FF != 23:                 # lwzx
                continue
            rd, ra = (w >> 21) & 31, (w >> 16) & 31
            if not any(words[j] == (0x7C0903A6 | rd << 21) for j in range(k + 1, min(n, k + 5))):
                continue                                                # mtctr rD
            bctr = next((base + 4 * j for j in range(k + 1, min(n, k + 7)) if words[j] == 0x4E800420), None)
            if bctr is None:
                continue
            lo = hi = None
            for j in range(k - 1, max(-1, k - 24), -1):
                x = words[j]
                if lo is None and x >> 26 == 14 and (x >> 21) & 31 == ra and (x >> 16) & 31 == ra:
                    lo = x & 0xFFFF
                    lo = lo - 0x10000 if lo & 0x8000 else lo
                elif lo is not None and x >> 26 == 15 and (x >> 21) & 31 == ra and (x >> 16) & 31 == 0:
                    hi = x & 0xFFFF
                    break
            if hi is None:
                continue
            table = ((hi << 16) + lo) & 0xFFFFFFFF
            for e in range(512):
                v = img.word(table + 4 * e)
                if v is None or not (bctr - 0x8000 <= v <= bctr + 0x8000):
                    break
                slots.add(table + 4 * e)
    return slots


def pointer_starts(img, funcs):
    """Destinos de punteros en los datos (vtables, tablas de callbacks) que caen en
    código que ninguna función confirmada cubre, justo después de un final o de
    relleno. Así aparecen los métodos que solo se llaman por vtable."""
    covered = sorted((a, a + z) for a, z, st in funcs if st == "confirmada" and z)
    cstarts = [a for a, _ in covered]
    segs = [(b, b + 4 * len(w)) for b, w in _text_words(img)]

    def in_text(v):
        return any(lo <= v < hi for lo, hi in segs)

    def in_confirmed(v):
        k = bisect.bisect_right(cstarts, v) - 1
        return k >= 0 and covered[k][0] <= v < covered[k][1]

    skip = jump_table_slots(img)
    out = set()
    d = img.dol
    for i in range(7, 18):
        if not d.sizes[i]:
            continue
        n = d.sizes[i] // 4
        words = struct.unpack_from(">%dI" % n, img.data, d.offs[i])
        for k, v in enumerate(words):
            if v & 3 or v < 0x80000000 or v in out or not in_text(v) or in_confirmed(v):
                continue
            if d.addrs[i] + 4 * k in skip:
                continue
            prev, cur = img.word(v - 4), img.word(v)
            if not cur or prev is None:
                continue
            if prev == 0 or is_terminator(prev):
                out.add(v)
    return out


def padding_starts(img):
    """Todo el código: un final (blr/bctr/b/rfi/trap o bl a algo que no vuelve)
    seguido de relleno de ceros y luego código alineado a 16 es un inicio de
    función. CodeWarrior nunca deja ceros dentro de una función, así que esto
    vale aunque el puerto haya estirado la función anterior por encima."""
    out = set()
    d = img.dol
    for i in range(7):
        if not d.sizes[i]:
            continue
        base, off, n = d.addrs[i], d.offs[i], d.sizes[i] // 4
        words = struct.unpack_from(">%dI" % n, img.data, off)
        k = 0
        while k < n:
            if words[k] != 0:
                k += 1
                continue
            z = k
            while k < n and words[k] == 0:
                k += 1
            if z == 0 or k >= n:
                continue
            prev = words[z - 1]
            if not (is_terminator(prev) or (prev >> 26 == 18 and prev & 1)):
                continue
            a = base + 4 * k
            if a % 16 == 0:
                out.add(a)
    return out


def sda_bases(img, init_registers):
    """r13 y r2 de los lis/ori (o addi) de __init_registers."""
    regs = {}
    for k in range(40):
        w = img.word(init_registers + 4 * k)
        if w is None:
            break
        op, rt, ra, imm = w >> 26, (w >> 21) & 31, (w >> 16) & 31, w & 0xFFFF
        if op == 15 and ra == 0 and rt in (2, 13):                  # lis rT, imm
            regs[rt] = imm << 16
        elif op == 24 and rt == ra and ra in regs:                   # ori rA, rA, imm
            regs[ra] |= imm
        elif op == 14 and rt == ra and rt in regs:                   # addi rT, rT, simm
            regs[rt] = (regs[rt] + (imm - 0x10000 if imm & 0x8000 else imm)) & 0xFFFFFFFF
        if w == 0x4E800020:
            break
    if 2 not in regs or 13 not in regs:
        raise ProyectoError(f"no encuentro lis/ori de r2 y r13 en __init_registers ({init_registers:08X})")
    return regs[13], regs[2]


def find_init_registers(img, symbols, entry):
    for addr, _size, name in symbols:
        if name == "__init_registers":
            try:
                sda_bases(img, addr)
                return addr
            except ProyectoError:
                break
    # respaldo: el primer bl desde el punto de entrada que cargue r2 y r13
    for k in range(64):
        w = img.word(entry + 4 * k)
        if w is not None and w >> 26 == 18 and w & 3 == 1:
            d = w & 0x03FFFFFC
            if d & 0x02000000:
                d -= 0x04000000
            target = (entry + 4 * k + d) & 0xFFFFFFFF
            try:
                sda_bases(img, target)
                return target
            except ProyectoError:
                continue
    raise ProyectoError("no encuentro __init_registers")


def thunk_ok(img, base, opcode):
    for k, reg in enumerate(range(14, 32)):
        w = img.word(base + 4 * k)
        if w is None or w >> 26 != opcode or (w >> 21) & 31 != reg or (w >> 16) & 31 != 11:
            return False
    return True


def find_thunks(img, symbols):
    """-> {prefijo: dirección de N=14}; comprueba las 18 instrucciones."""
    by_name = {}
    for addr, _s, name in symbols:
        by_name.setdefault(name, addr)
    out = {}
    for prefix, (func, opcode) in THUNKS.items():
        base = by_name.get(func)
        if base is not None and thunk_ok(img, base, opcode):
            out[prefix] = base
            continue
        # no está o no cuadra: buscarlo en todo el código
        for seg_addr, seg_size in img.text_segments():
            a = seg_addr
            while a < seg_addr + seg_size - 72:
                if thunk_ok(img, a, opcode):
                    out[prefix] = a
                    break
                a += 4
            if prefix in out:
                break
        if prefix not in out:
            raise ProyectoError(f"no encuentro {func} (thunks {prefix}14..31) en tu DOL")
    return out


def build_map(symbols, rel_map_path, thunks):
    entries = {}
    for addr, _size, name in symbols:
        entries.setdefault(addr, name)
    if rel_map_path and os.path.isfile(rel_map_path):
        for line in _lines(rel_map_path):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            a, _, name = line.partition(" ")
            entries.setdefault(int(a, 16), name.strip() or f"0x{a}")
    # los thunks llevan el nombre que reconoce el traductor (y nada más en esa dirección)
    for prefix, base in thunks.items():
        for k, reg in enumerate(range(14, 32)):
            entries[base + 4 * k] = f"{prefix}{reg}"
    return entries


def write_yaml(path, juego, sha, entry, sda, sda2, proj_rel, sondeo=False, runtime_rel=None):
    pid = f"skyward-{juego.lower()}"
    # Siempre P: para el runtime de WiiCompiled "P" es la región de identidad
    # (las direcciones se usan tal cual). E o J las convertiría con las tablas
    # de Mario Kart.
    region = "P"
    if runtime_rel:
        runtime_block = (f"  # fase 2: la copia del runtime llevada a {juego} (tools/runtime/ss_runtime.py)\n"
                         f"  native_registration_root: {runtime_rel}/src\n"
                         f"  native_index: {proj_rel}/native-index.json\n"
                         f"  native_abi_directories:\n    - {runtime_rel}/src/hle/gx_tuna\n")
    else:
        runtime_block = (f"  # fase 1: sin sustituciones nativas (las de Mario Kart no valen aquí)\n"
                         f"  native_registration_root: {proj_rel}/native\n"
                         f"  native_index: {proj_rel}/native-index.json\n"
                         f"  native_abi_directories: []\n")
    text = f"""schema_version: 1
workspace_root: ../..

# Zelda Skyward Sword ({juego}) para Tuna Skyward. Generado por tools/ss_proyecto.py:
# no lo edites a mano, vuelve a generarlo. Deriva de TU disco: no se sube.
project:
  id: {pid}
  display_name: Tuna Skyward {juego}
  game_id: {juego}
  region: {region}
  base_manifest_format: skyward-recomp-base-manifest
  base_manifest_stem: skyward_base

memory:
  base: 0x80000000
  # RAM de la Wii + ventana de los RELs pre-enlazados (0x81800000-0x82400000)
  size: 0x{REL_WINDOW_END - 0x80000000:08X}
  sda_base: 0x{sda:08X}
  sda2_base: 0x{sda2:08X}

inputs:
  dol:
    path: Assets/skyward/{juego}/main_rels.dol
    sha256: {sha}

translation:
  entry_points:
    - 0x{entry:08X}
  function_map:
    path: {proj_rel}/MAP.txt
  # sondeo (fase 1): las instrucciones que no sabe traducir quedan como trampas
  # UNDEFINED(...) para listarlas todas de una vez; una compilación así no sirve
  allow_unsupported_instructions: {"true" if sondeo else "false"}

runtime:
{runtime_block}
output:
  root: generated-{pid}
  functions: functions
  runtime_config: RuntimeConfig.h
  data_initializer: data_sections_init.cpp
  base_manifest: ../build/{pid}/skyward_base_manifest.json
"""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_project(prelink, config, ws, juego, sondeo=False):
    dol_path = os.path.join(prelink, "main_rels.dol")
    if not os.path.isfile(dol_path):
        raise ProyectoError(f"falta {dol_path}: corre antes tools/rel_prelink.py")
    if not os.path.isdir(os.path.join(ws, "translator")):
        raise ProyectoError(f"{ws} no parece la copia de WiiCompiled (falta translator/)")
    with open(dol_path, "rb") as fh:
        dol_bytes = fh.read()
    img = Image(dol_bytes)
    entry = img.dol.entry
    symbols = read_symbols(os.path.join(config, "symbols.txt"))
    init_regs = find_init_registers(img, symbols, entry)
    sda, sda2 = sda_bases(img, init_regs)
    thunks = find_thunks(img, symbols)
    entries = build_map(symbols, os.path.join(prelink, "MAP_rels.txt"), thunks)
    funcs = read_funcs(os.path.join(config, "symbols.txt")) + rel_funcs(config, os.path.join(prelink, "rel_slots.json"))
    gaps = fill_gaps(img, funcs, entries)
    for a in gaps:
        entries[a] = f"tuna_hueco_{a:08X}"

    pid = f"skyward-{juego.lower()}"
    proj_rel = f"projects/{pid}"
    proj = os.path.join(ws, proj_rel)
    os.makedirs(os.path.join(proj, "native"), exist_ok=True)
    with open(os.path.join(proj, "native", "LEEME.txt"), "w", encoding="utf-8") as fh:
        fh.write("Sustituciones nativas de Tuna Skyward. Vacía en la fase 1.\n")
    assets = os.path.join(ws, "Assets", "skyward", juego)
    os.makedirs(assets, exist_ok=True)
    shutil.copyfile(dol_path, os.path.join(assets, "main_rels.dol"))
    with open(os.path.join(proj, "MAP.txt"), "w", encoding="utf-8") as fh:
        fh.write(f"# {juego}: funciones del DOL (símbolos de zeldaret/ss portados) + RELs pre-enlazados\n")
        for a in sorted(entries):
            fh.write(f"{a:08x} {entries[a]}\n")
    runtime_rel = f"runtime-{pid}" if os.path.isdir(os.path.join(ws, f"runtime-{pid}", "src")) else None
    write_yaml(os.path.join(proj, "recomp.yml"), juego, hashlib.sha256(dol_bytes).hexdigest(),
               entry, sda, sda2, proj_rel, sondeo, runtime_rel)
    info = {"proyecto": f"{proj_rel}/recomp.yml", "entrada": f"{entry:08X}", "sda_base": f"{sda:08X}",
            "sda2_base": f"{sda2:08X}", "init_registers": f"{init_regs:08X}",
            "thunks": {k: f"{v:08X}" for k, v in thunks.items()}, "funciones_en_map": len(entries),
            "funciones_en_huecos": len(gaps),
            "runtime": runtime_rel or "sin sustituciones (fase 1)"}
    with open(os.path.join(proj, "huecos.txt"), "w", encoding="utf-8") as fh:
        fh.write("# funciones que el puerto de símbolos no ubicó, encontradas en los huecos del código\n")
        fh.writelines(f"{a:08X}\n" for a in gaps)
    with open(os.path.join(proj, "proyecto.json"), "w", encoding="utf-8") as fh:
        json.dump(info, fh, indent=1)
    return info


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prelink", required=True, help="salida de rel_prelink.py (main_rels.dol, MAP_rels.txt)")
    ap.add_argument("--config", required=True, help="config/SOUP01 (o third_party/ss/config/SOUE01)")
    ap.add_argument("--ws", required=True, help="copia de WiiCompiled de Tuna Kart (third_party/wiicompiled-tuna)")
    ap.add_argument("--juego", default="SOUP01")
    ap.add_argument("--sondeo", action="store_true",
                    help="deja como trampas las instrucciones que no sabe traducir, para listarlas todas")
    a = ap.parse_args()
    try:
        info = make_project(a.prelink, a.config, a.ws, a.juego, a.sondeo)
    except ProyectoError as e:
        sys.exit(f"ss_proyecto: {e}")
    print(json.dumps(info, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
