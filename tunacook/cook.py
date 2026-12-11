"""Orquestador: disco -> recetas -> trabajadores en paralelo -> .pak"""
import fnmatch
import json
import os
import struct
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait

from . import gxtex, lz, media, rarc, texenc, texscan, u8, yaz0
from .common import crc32, log, norm_path, path_key, pool_context, tex_key
from .pak import K_AUDIO, K_FILE, K_META, K_MOVIE, K_TEX, PakWriter

HERE = os.path.dirname(__file__)
STUB_MAGIC = b"TUNATXK1"


def load_json(kind, name):
    with open(os.path.join(HERE, kind, name + ".json"), encoding="utf-8") as fh:
        return json.load(fh)


def find_recipe(gid):
    folder = os.path.join(HERE, "games")
    for fn in sorted(os.listdir(folder)):
        r = load_json("games", fn[:-5])
        if any(fnmatch.fnmatch(gid, pat) for pat in r.get("ids", [])):
            return r
    return load_json("games", "generic")


def rule_for(recipe, rel):
    for rule in recipe["rules"]:
        for pat in rule["match"].split("|"):
            if fnmatch.fnmatch(rel.lower(), pat):
                return rule
    return {"action": "store"}


# ------------------------------------------------------------ texturas ----
def texture_key_for(buf, ref):
    raw = bytes(buf[ref.data_off:ref.data_off + ref.base_size])
    c = crc32(raw)
    if ref.tlut_off is not None:
        c = crc32(bytes(buf[ref.tlut_off:ref.tlut_off + ref.tlut_count * 2]), c)
    return tex_key(c, ref.fmt, ref.w, ref.h), c


def cook_textures(name, buf: bytearray, profile, stub=True):
    """Cocina las texturas de un archivo (en sitio). -> [(key, ttx, info)]"""
    out = []
    for ref in texscan.scan(name, buf):
        try:
            key, c = texture_key_for(buf, ref)
            tlut = None
            if ref.tlut_off is not None:
                tlut = gxtex.decode_tlut(bytes(buf[ref.tlut_off:]), ref.tlut_fmt, ref.tlut_count)
            img = gxtex.decode(bytes(buf[ref.data_off:]), ref.fmt, ref.w, ref.h, tlut)
            ttx, f = texenc.build_ttx(ref.fmt, img, ref.levels, profile)
            out.append((key, ttx, (ref.origin, gxtex.NAMES[ref.fmt], texenc.FMT_NAME[f],
                                   ref.w, ref.h, ref.full_size, len(ttx))))
            if stub:
                size = ref.full_size
                if ref.data_off + size > len(buf):
                    size = ref.base_size
                s = STUB_MAGIC + struct.pack("<QIHHI", key, ref.fmt, ref.w, ref.h, c)
                buf[ref.data_off:ref.data_off + size] = s + bytes(size - len(s))
        except Exception as e:  # una textura rara no debe tirar todo el cocinado
            out.append((None, None, (ref.origin, "ERROR", str(e), 0, 0, 0, 0)))
    return out


# ----------------------------------------------------------- trabajador ---
def work(task):
    rel, path, rule, profile, opts = task
    with open(path, "rb") as fh:
        data = fh.read()
    action = rule.get("action", "store")
    res = {"rel": rel, "files": [], "tex": [], "log": []}
    try:
        if action == "skip":
            return res
        if action == "movie":
            if opts.get("movies", True):
                mpg = media.thp_to_mpeg(rel, data, profile.get("movie_width", 640),
                                        profile.get("movie_qscale", 3))
                res["files"].append((rel + ".mpg", mpg, K_MOVIE, False))
            if rule.get("keep_original"):
                res["files"].append((rel, data, K_FILE, True))
            return res
        if action == "audio_stream":
            oggs = media.audio_to_ogg(rel, data, profile.get("vorbis_quality", 4))
            for i, ogg in enumerate(oggs):
                res["files"].append((rel + (".ogg" if i == 0 else f".p{i}.ogg"), ogg, K_AUDIO, False))
            if rule.get("keep_original", True):
                res["files"].append((rel, data, K_FILE, True))
            return res
        if action in ("archive", "texture_container"):
            was_yaz0 = yaz0.is_yaz0(data)
            # LZ solo por extensión: muchos archivos empiezan por 0x10/0x11 sin serlo
            was_lz = not was_yaz0 and rel.lower().endswith(".lz") and lz.is_lz(data)
            if was_yaz0:
                buf = bytearray(yaz0.decompress(data))
            elif was_lz:
                buf = bytearray(lz.decompress(data))
            else:
                buf = bytearray(data)
            container = rarc if rarc.is_rarc(buf) else (u8 if u8.is_u8(buf) else None)
            if container:
                arc = container.parse(bytes(buf))
                for f in arc.files:
                    inner = bytearray(arc.get(f))
                    if yaz0.is_yaz0(inner) or (f.path.lower().endswith(".lz") and lz.is_lz(inner)):
                        res.setdefault("nested", []).append(f"{rel}:{f.path}")
                        continue
                    cooked = cook_textures(f"{rel}:{f.path}", inner, profile, opts["stub"])
                    if cooked:
                        arc.put(f, bytes(inner))
                        res["tex"] += cooked
                buf = arc.data
            else:
                res["tex"] += cook_textures(rel, buf, profile, opts["stub"])
            if was_yaz0 and rule.get("keep_yaz0", False):
                buf = yaz0.compress_store(bytes(buf))
            elif was_lz:
                # el juego elige el descompresor por la extensión: tiene que seguir
                # siendo LZ. Solo literales: el descompresor nativo lo copia casi
                # como memcpy (ver lz.py).
                buf = lz.compress_store(bytes(buf))
            res["files"].append((rel, bytes(buf), K_FILE, True))
            return res
        res["files"].append((rel, data, K_FILE, True))
    except Exception as e:
        res["log"].append(f"{rel}: {e} (se guarda sin cocinar)")
        res["files"] = [(rel, data, K_FILE, True)]
    return res


# ------------------------------------------------------------- principal --
def cook(root, out_pak, gid, profile_name="rg35xxh", jobs=None, stub=True, movies=True,
         only=None):
    recipe = find_recipe(gid)
    profile = load_json("profiles", profile_name)
    if stub and not recipe.get("stub_textures", True):
        # la receta sabe que su backend no lee stubs (p. ej. SB4): nunca insertarlos
        log(f"receta '{recipe['name']}': sin stubs de textura")
        stub = False
    from . import __version__
    log(f"Tuna {__version__} | juego {gid} -> receta '{recipe['name']}', perfil '{profile_name}', "
        f"astcenc={'sí' if texenc.ASTCENC else 'NO (fallback ETC/16-bit)'}")
    tasks = []
    for base in ("files", "sys"):
        top = os.path.join(root, base)
        for dp, _dn, fns in os.walk(top):
            for fn in fns:
                full = os.path.join(dp, fn)
                rel = norm_path(os.path.relpath(full, root if base == "sys" else top))
                if only and not any(fnmatch.fnmatch(rel, p) for p in only):
                    continue
                rule = rule_for(recipe, rel)
                tasks.append((rel, full, rule, profile, {"stub": stub, "movies": movies}))
    tasks.sort(key=lambda t: -os.path.getsize(t[1]))  # grandes primero
    pak = PakWriter(out_pak, gid)
    report = {"game": gid, "recipe": recipe["name"], "textures": [], "errors": [], "nested_yaz0": []}
    t0, done = time.time(), 0
    # pocos trabajadores: cada uno puede tener en RAM un THP o un .arc enorme
    jobs = jobs or max(1, min(os.cpu_count() or 2, 4))
    log(f"{len(tasks)} archivos, {jobs} trabajadores")
    with ProcessPoolExecutor(max_workers=jobs, mp_context=pool_context()) as ex:
        queue = list(reversed(tasks))
        pending = set()

        def refill():
            while queue and len(pending) < jobs * 2:  # no encolar todo: limita la RAM
                pending.add(ex.submit(work, queue.pop()))

        refill()
        while pending:
            finished, rest = wait(pending, return_when=FIRST_COMPLETED)
            pending.clear()
            pending.update(rest)
            refill()
            for fut in finished:
                r = fut.result()
                for name, data, kind, comp in r["files"]:
                    pak.add(path_key(name), data, kind, name, compress=comp)
                for key, ttx, info in r["tex"]:
                    if key is None:
                        report["errors"].append(info)
                        continue
                    pak.add(key, ttx, K_TEX, None, compress=True)
                    report["textures"].append(info)
                report["errors"] += r["log"]
                report["nested_yaz0"] += r.get("nested", [])
                done += 1
                if done % 50 == 0 or done == len(tasks):
                    log(f"{done}/{len(tasks)} archivos ({time.time() - t0:.0f}s)")
    manifest = json.dumps({"game": gid, "recipe": recipe["name"], "profile": profile_name,
                           "stub_textures": stub, "tuna_pak": 1}).encode()
    pak.add(path_key("tuna/manifest.json"), manifest, K_META, "tuna/manifest.json")
    pak.close()
    report["pak_bytes"] = os.path.getsize(out_pak)
    report["raw_bytes"] = pak.raw_total
    with open(out_pak + ".report.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)
    log(f"listo: {out_pak} ({report['pak_bytes'] / 2**20:.1f} MiB, "
        f"{len(report['textures'])} texturas, {len(report['errors'])} avisos)")
    return report
