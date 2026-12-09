"""Utilitários para o FFmpeg: localizar o executável, detectar o encoder e consultar vídeos.

Só o ``ffmpeg.exe`` é necessário (o ``ffprobe.exe`` foi dispensado para o
executável ficar ~230 MB menor: as informações dos vídeos são lidas do próprio
cabeçalho que o ffmpeg imprime).

Ordem de busca do ``ffmpeg.exe``:
1. junto do executável empacotado (PyInstaller → ``_internal/ffmpeg``);
2. ``vendor/ffmpeg`` dentro do projeto;
3. variável ``PATH`` do sistema.
"""

from __future__ import annotations

import functools
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class FFmpegError(RuntimeError):
    pass


def _candidate_dirs() -> list[Path]:
    dirs = []
    if getattr(sys, "frozen", False):
        dirs.append(Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "ffmpeg")
        dirs.append(Path(sys.executable).parent / "ffmpeg")
    dirs.append(Path(__file__).resolve().parents[2] / "vendor" / "ffmpeg")
    return dirs


@functools.cache
def tool(name: str) -> str:
    """Caminho completo do ``ffmpeg``."""
    for d in _candidate_dirs():
        exe = d / f"{name}.exe"
        if exe.is_file():
            return str(exe)
    found = shutil.which(name)
    if found:
        return found
    raise FFmpegError(
        f"{name}.exe não encontrado. Instale o FFmpeg (winget install Gyan.FFmpeg) "
        f"ou coloque-o em vendor/ffmpeg."
    )


def run(args: list[str], timeout: float | None = None) -> subprocess.CompletedProcess:
    """Executa o ffmpeg sem abrir janela de console e levanta erro legível."""
    proc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          creationflags=CREATE_NO_WINDOW, timeout=timeout)
    if proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-8:])
        raise FFmpegError(f"Falha ao executar {Path(args[0]).name}:\n{tail}")
    return proc


def popen(args: list[str], **kw) -> subprocess.Popen:
    return subprocess.Popen(args, creationflags=CREATE_NO_WINDOW, **kw)


# ------------------------------------------------------------------ probe
@dataclass
class MediaInfo:
    duration: float
    width: int = 0
    height: int = 0
    has_audio: bool = False


_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_VIDEO_RE = re.compile(r"Stream #\S+.*?: Video: .*?\b(\d{2,5})x(\d{2,5})\b")
_AUDIO_RE = re.compile(r"Stream #\S+.*?: Audio: ")
_OUT_TIME_RE = re.compile(r"out_time_us=(\d+)")


def parse_header(text: str) -> MediaInfo:
    """Extrai duração, tamanho e presença de áudio do texto que ``ffmpeg -i`` imprime."""
    info = MediaInfo(duration=0.0)
    m = _DURATION_RE.search(text)
    if m:
        h, mnt, sec = m.groups()
        info.duration = int(h) * 3600 + int(mnt) * 60 + float(sec)
    v = _VIDEO_RE.search(text)
    if v:
        info.width, info.height = int(v.group(1)), int(v.group(2))
    info.has_audio = bool(_AUDIO_RE.search(text))
    return info


def probe(path: Path | str) -> MediaInfo:
    """Informações de um vídeo usando só o ffmpeg."""
    path = str(path)
    if not Path(path).is_file():
        raise FFmpegError(f"Arquivo não encontrado: {path}")
    # sem arquivo de saída o ffmpeg só imprime o cabeçalho (e sai com código 1, o que é esperado)
    head = subprocess.run([tool("ffmpeg"), "-hide_banner", "-nostdin", "-i", path],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          creationflags=CREATE_NO_WINDOW)
    info = parse_header(head.stderr)
    if not info.width and not info.has_audio:
        raise FFmpegError(f"Não foi possível ler o vídeo {Path(path).name}.")
    if info.duration <= 0:
        # cabeçalho sem duração ("N/A"): lê o arquivo inteiro sem decodificar
        out = run([tool("ffmpeg"), "-hide_banner", "-nostdin", "-v", "error", "-i", path,
                   "-map", "0", "-c", "copy", "-f", "null", "-progress", "pipe:1", "-"]).stdout
        times = _OUT_TIME_RE.findall(out)
        if times:
            info.duration = int(times[-1]) / 1e6
    return info


# -------------------------------------------------------------- encoders
# Encoders de hardware em ordem de preferência, com parâmetros de qualidade
# equivalentes (~CRF 23 do x264). O primeiro que funcionar de verdade é usado.
ENCODERS: dict[str, list[str]] = {
    "h264_nvenc": ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "23", "-b:v", "0"],
    "h264_qsv": ["-c:v", "h264_qsv", "-preset", "veryfast", "-global_quality", "23"],
    "h264_amf": ["-c:v", "h264_amf", "-quality", "balanced", "-rc", "cqp",
                 "-qp_i", "22", "-qp_p", "24"],
    "libx264": ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23"],
}


@functools.cache
def best_encoder() -> str:
    """Testa cada encoder com um vídeo sintético de 0,1 s e devolve o primeiro que funciona."""
    for name, opts in ENCODERS.items():
        try:
            run([tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                 "-i", "color=c=black:s=640x360:r=30:d=0.1", *opts,
                 "-pix_fmt", "yuv420p", "-f", "null", "-"], timeout=20)
            return name
        except (FFmpegError, subprocess.TimeoutExpired):
            continue
    return "libx264"


def encoder_args(name: str | None = None) -> list[str]:
    return list(ENCODERS[name or best_encoder()])
