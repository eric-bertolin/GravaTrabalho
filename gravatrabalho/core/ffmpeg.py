"""Utilitários para o FFmpeg: localizar o executável, detectar o encoder e consultar vídeos.

Ordem de busca do ``ffmpeg.exe``/``ffprobe.exe``:
1. junto do executável empacotado (PyInstaller → ``_internal/ffmpeg``);
2. ``vendor/ffmpeg`` dentro do projeto;
3. variável ``PATH`` do sistema.
"""

from __future__ import annotations

import functools
import json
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
    """Caminho completo de ``ffmpeg`` ou ``ffprobe``."""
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
    """Executa ffmpeg/ffprobe sem abrir janela de console e levanta erro legível."""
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


def probe(path: Path | str) -> MediaInfo:
    out = run([tool("ffprobe"), "-v", "error", "-print_format", "json",
               "-show_format", "-show_streams", str(path)]).stdout
    data = json.loads(out)
    info = MediaInfo(duration=float(data.get("format", {}).get("duration", 0) or 0))
    for s in data.get("streams", []):
        if s.get("codec_type") == "video" and not info.width:
            info.width, info.height = int(s.get("width", 0)), int(s.get("height", 0))
            if not info.duration and s.get("duration"):
                info.duration = float(s["duration"])
        elif s.get("codec_type") == "audio":
            info.has_audio = True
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
