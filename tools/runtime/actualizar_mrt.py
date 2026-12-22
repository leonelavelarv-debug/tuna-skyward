#!/usr/bin/env python3
"""Actualización incremental de la copia privada de GX sin volver a traducir."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

import ss_runtime


def update(ws):
    ws = Path(ws).absolute()
    runtime = ws / "runtime-skyward-soup01"
    ss_runtime.require_private_tree(str(runtime))
    dst = runtime / "tuna_gx" / "src"
    if not (dst / "ss_xfb.h").is_file():
        sys.exit("Se necesita el runtime con XFB. En el proyecto preparado ejecuta bash scripts/preparar_runtime.sh")
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        (stage / "cmake").mkdir()
        shutil.copyfile(ws / "runtime/cmake/TunaGx.cmake", stage / "cmake/TunaGx.cmake")
        ss_runtime.patch_tuna_gx_alpha(str(stage), str(ws))
        src = stage / "tuna_gx/src"
        if not (src / "host.cpp").is_file() or "[ss-mrt]" not in (src / "host.cpp").read_text():
            sys.exit("No se pudo generar el host MRT. La instalación sigue intacta.")
        if "[ss-cs-inicio]" not in (src/"gl_renderer.cpp").read_text() or "ss_cs::trial.report()" not in (src/"host.cpp").read_text():
            sys.exit("No se encontró la integración CS. Se conserva el runtime anterior.")
        names = ("ss_mrt.h", "ss_present.h", "ss_cs.h", "ss_flujo.h", "gl_renderer.cpp", "host.cpp")
        for header in src.glob("ss_*.h"):
            local = dst / header.name
            if header.name not in names and (not local.is_file() or local.read_bytes()!=header.read_bytes()):
                sys.exit(f"Cabecera incompatible {header.name}. Revisa la versión del runtime antes de continuar.")
        changed = [n for n in names if not (dst/n).exists() or (dst/n).read_bytes()!=(src/n).read_bytes()]
        if not changed:
            print("MRT y CS ya están integrados en la copia privada.")
            return
        backup = Path(tempfile.mkdtemp(prefix="respaldo-mrt-",dir=ws))
        print("Respaldo de los archivos anteriores en", backup)
        for name in changed:
            if (dst/name).exists():
                shutil.copy2(dst/name,backup/name)
        written = []
        # Una sustitución por archivo, en el mismo volumen, sin alterar los
        # tiempos de las demás cabeceras que Ninja utiliza como dependencias.
        with tempfile.TemporaryDirectory(dir=ws) as staging:
            try:
                for name in changed:
                    temp = Path(staging)/name
                    shutil.copyfile(src/name,temp)
                    os.replace(temp,dst/name)
                    written.append(name)
            except OSError:
                for name in reversed(written):
                    if (backup/name).exists():
                        shutil.copy2(backup/name,dst/name)
                    else:
                        (dst/name).unlink()
                raise
        print("Archivos actualizados en Tuna GX de Skyward", ", ".join(written))


if __name__ == "__main__":
    update(sys.argv[1])
