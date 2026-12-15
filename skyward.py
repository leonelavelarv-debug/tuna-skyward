#!/usr/bin/env python3
"""Tuna Skyward — cocina tu disco de Skyward Sword (SOUP01 o SOUE01) en un .pak
optimizado para la Anbernic RG35XX H.

  python3 skyward.py cook  /mnt/c/juegos/SOUP01  -o skyward.pak
  python3 skyward.py info  skyward.pak
  python3 skyward.py get   skyward.pak  rels.arc  -o rels.arc
"""
import argparse
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tunacook import __version__, cook, disc  # noqa: E402
from tunacook.common import path_key  # noqa: E402
from tunacook.pak import KIND_NAME, PakReader  # noqa: E402


def cmd_cook(a):
    work = a.work or os.path.join(tempfile.gettempdir(), "tuna-work")
    os.makedirs(work, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cook-", dir=work) as staging:
        root = disc.extract(a.disc, staging, a.dolphin_tool)
        gid = a.game_id or disc.game_id(root)
        out = a.output or cook.find_recipe(gid).get("pak_name", "game.pak")
        only = a.only.split(",") if a.only else None
        cook.cook(root, out, gid, a.profile, a.jobs, stub=not a.no_stub,
                  movies=not a.no_movies, only=only)


def cmd_gpu(a):
    from tunacook import gpu
    gpu.build(a.data, a.output, a.color)


def cmd_info(a):
    p = PakReader(a.pak)
    kinds, raw, stored, fmts = {}, 0, 0, {}
    for e in p.entries:
        k = KIND_NAME.get(e[4], "?")
        kinds[k] = kinds.get(k, 0) + 1
        raw += e[3]
        stored += e[2]
    print(f"Tuna pak v{p.version}  juego={p.game_id}  entradas={len(p.entries)}")
    print(f"  datos: {stored / 2**20:.1f} MiB guardados / {raw / 2**20:.1f} MiB reales")
    for k, n in sorted(kinds.items()):
        print(f"  {k:7s} {n}")
    if a.list:
        for e in p.entries:
            nm = p.name(e) or f"<{KIND_NAME.get(e[4])} {e[0]:016x}>"
            print(f"  {e[3]:>10d}  {KIND_NAME.get(e[4], '?'):6s}  {nm}")


def cmd_get(a):
    p = PakReader(a.pak)
    data = p.read(path_key(a.path))
    with open(a.output or os.path.basename(a.path), "wb") as fh:
        fh.write(data)


def main():
    ap = argparse.ArgumentParser(prog="skyward", description=f"Tuna Skyward (cocinador {__version__})")
    sp = ap.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("cook", help="disco -> .pak optimizado")
    c.add_argument("disc", help="ISO/RVZ/WBFS o carpeta extraída")
    c.add_argument("-o", "--output")
    c.add_argument("--profile", default="rg35xxh")
    c.add_argument("--game-id")
    c.add_argument("--jobs", type=int)
    c.add_argument("--work", help="carpeta temporal")
    c.add_argument("--dolphin-tool")
    c.add_argument("--no-stub", action="store_true", help="no sustituir texturas por stubs")
    c.add_argument("--no-movies", action="store_true", help="omitir cinemáticas")
    c.add_argument("--only", help="patrones separados por coma (para pruebas)")
    c.set_defaults(fn=cmd_cook)
    t = sp.add_parser("texturas", help="prepara las texturas GPU de SOUP01 para el port")
    t.add_argument("data", help="carpeta DATA del disco extraído")
    t.add_argument("-o", "--output", default="build-gpu/texturas.tgx")
    t.add_argument("--color", choices=["auto","astc","etc2","exacto"], default="auto")
    t.set_defaults(fn=cmd_gpu)
    i = sp.add_parser("info")
    i.add_argument("pak")
    i.add_argument("--list", action="store_true")
    i.set_defaults(fn=cmd_info)
    g = sp.add_parser("get")
    g.add_argument("pak")
    g.add_argument("path")
    g.add_argument("-o", "--output")
    g.set_defaults(fn=cmd_get)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
