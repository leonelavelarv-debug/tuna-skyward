"""Extracción del disco (ISO / RVZ / WBFS / GCZ) con DolphinTool.

DolphinTool viene con Dolphin. En Windows: DolphinTool.exe; en Linux/WSL:
dolphin-tool. También se acepta una carpeta ya extraída (con sys/ y files/).
"""
import os
import shutil
import subprocess

TOOLS = ("dolphin-tool", "DolphinTool", "DolphinTool.exe", "dolphin-emu-tool")


def find_tool(explicit=None):
    if explicit:
        return explicit
    for t in TOOLS:
        p = shutil.which(t)
        if p:
            return p
    return None


def find_root(folder):
    """Busca la carpeta que contiene sys/main.dol y files/."""
    for root, dirs, files in os.walk(folder):
        if "sys" in dirs and "files" in dirs and \
                os.path.isfile(os.path.join(root, "sys", "main.dol")):
            return root
    return None


def game_id(root):
    p = os.path.join(root, "sys", "boot.bin")
    if os.path.isfile(p):
        with open(p, "rb") as fh:
            return fh.read(6).decode("ascii", "replace")
    return "UNKNWN"


def extract(disc, workdir, tool=None):
    if os.path.isdir(disc):
        root = find_root(disc)
        if not root:
            raise RuntimeError(f"{disc}: no encuentro sys/main.dol ni files/")
        return root
    tool = find_tool(tool)
    if not tool:
        raise RuntimeError("DolphinTool no encontrado. Instala Dolphin o usa --dolphin-tool RUTA, "
                           "o extrae el disco tú mismo y pasa la carpeta.")
    out = os.path.join(workdir, "disc")
    # Cada extracción debe empezar vacía, aunque una anterior se haya interrumpido.
    os.makedirs(out, exist_ok=False)
    subprocess.run([tool, "extract", "-i", disc, "-o", out], check=True)
    root = find_root(out)
    if not root:
        raise RuntimeError("DolphinTool terminó pero no hay sys/main.dol en la salida")
    return root
