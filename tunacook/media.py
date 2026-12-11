"""Audio y video: streams Wii -> Ogg Vorbis, THP -> MPEG-1.

- Audio: AST/BRSTM/DSP se transcodifican con ffmpeg a Ogg Vorbis conservando
  la frecuencia original (32 kHz) y los puntos de loop como comentarios
  LOOPSTART/LOOPLENGTH. En la consola se decodifica con stb_vorbis en un
  hilo propio (otro núcleo del A53): cero trabajo para el hilo del juego.
- Video: THP (MJPEG + ADPCM) -> MPEG-1 + MP2, que pl_mpeg decodifica muy
  barato; la conversión YUV->RGB se hace en el shader. Resultado: cinemáticas
  a su framerate original sin tirones.
"""
import os
import shutil
import struct
import subprocess
import tempfile

FFMPEG = shutil.which("ffmpeg")


def need_ffmpeg():
    if not FFMPEG:
        raise RuntimeError("ffmpeg no encontrado: en WSL ejecuta 'sudo apt install ffmpeg'")


def loop_info(name: str, data: bytes):
    """-> (sample_rate, loop_start, loop_end) o None."""
    try:
        if data[:4] == b"STRM":  # AST (JAudio)
            loop = struct.unpack_from(">H", data, 0x0E)[0]
            rate, total, ls, le = struct.unpack_from(">IIII", data, 0x10)
            return (rate, ls, le) if loop else None
        if data[:4] == b"RSTM":  # BRSTM
            head = struct.unpack_from(">I", data, 0x10)[0]
            sub = struct.unpack_from(">I", data, head + 0x0C)[0] + head + 8
            loop = data[sub + 1]
            rate = struct.unpack_from(">H", data, sub + 4)[0]
            ls, total = struct.unpack_from(">II", data, sub + 8)
            return (rate, ls, total) if loop else None
    except (struct.error, IndexError):
        pass
    return None


def _run(args):
    # "fatal": los avisos de ffmpeg no son errores de Tuna; si algo falla de
    # verdad, la excepción se registra en galaxy.pak.report.json
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "fatal", "-y"] + args, check=True)


def channel_count(name: str, data: bytes) -> int:
    try:
        if data[:4] == b"STRM":
            return struct.unpack_from(">H", data, 0x0C)[0]
        if data[:4] == b"RSTM":
            head = struct.unpack_from(">I", data, 0x10)[0]
            sub = struct.unpack_from(">I", data, head + 0x0C)[0] + head + 8
            return data[sub + 2]
    except (struct.error, IndexError):
        pass
    return 2


def audio_to_ogg(name: str, data: bytes, quality: int = 4) -> list:
    """Devuelve una lista de Ogg estéreo, uno por cada par de canales.

    Galaxy usa streams de 4+ canales: el par 0 es la música base y los
    siguientes son capas que el juego sube o baja (p. ej. al correr o al
    entrar en una zona). Mezclarlas todas sonaría mal, así que cada par se
    guarda aparte: <ruta>.ogg, <ruta>.p1.ogg, <ruta>.p2.ogg...
    """
    need_ffmpeg()
    ext = os.path.splitext(name)[1].lower() or ".bin"
    info = loop_info(name, data)
    nch = max(1, channel_count(name, data))
    out = []
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "in" + ext)
        with open(src, "wb") as fh:
            fh.write(data)
        pairs = range(0, nch, 2) if nch > 2 else [None]
        for i, first in enumerate(pairs):
            dst = os.path.join(td, f"out{i}.ogg")
            args = ["-i", src, "-vn"]
            if first is not None:
                second = first + 1 if first + 1 < nch else first
                args += ["-af", f"pan=stereo|c0=c{first}|c1=c{second}"]
            args += ["-c:a", "libvorbis", "-q:a", str(quality)]
            if info:
                _rate, ls, le = info
                args += ["-metadata", f"LOOPSTART={ls}", "-metadata", f"LOOPLENGTH={max(0, le - ls)}"]
            _run(args + [dst])
            with open(dst, "rb") as fh:
                out.append(fh.read())
    return out


def thp_to_mpeg(name: str, data: bytes, width: int = 640, qscale: int = 3) -> bytes:
    """THP -> MPEG-1 PS (video mpeg1video + audio mp2)."""
    need_ffmpeg()
    with tempfile.TemporaryDirectory() as td:
        src, dst = os.path.join(td, "in.thp"), os.path.join(td, "out.mpg")
        with open(src, "wb") as fh:
            fh.write(data)
        vf = f"scale='min({width},iw)':-2:flags=lanczos"
        tolerant = ["-err_detect", "ignore_err", "-fflags", "+discardcorrupt", "-i", src]
        video = ["-vf", vf, "-c:v", "mpeg1video", "-q:v", str(qscale), "-bf", "0", "-g", "15"]
        try:
            _run(tolerant + video + ["-c:a", "mp2", "-b:a", "192k", "-ar", "32000", "-f", "mpeg", dst])
        except subprocess.CalledProcessError:
            # algunos THP traen paquetes ADPCM que ffmpeg no acepta: video sin audio
            _run(tolerant + video + ["-an", "-f", "mpeg", dst])
        with open(dst, "rb") as fh:
            return fh.read()
