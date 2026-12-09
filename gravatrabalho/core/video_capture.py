"""Grava UM segmento de vídeo (sem áudio) com o FFmpeg.

Usa o filtro ``gfxcapture`` (Windows Graphics Capture). Ele funciona em
notebooks com duas placas de vídeo (Intel + NVIDIA), onde o ``ddagrab``
(Desktop Duplication) falha com "Selected output not supported", e respeita
janelas marcadas com ``exclude_from_capture`` (a barra de controles).

Cada pausa encerra um segmento; ao parar, os segmentos são concatenados.
O arquivo é .mkv porque continua legível mesmo se o processo for interrompido.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from ..storage.folder_config import Rect
from . import ffmpeg
from .capture_area import crop_values

FPS = 30


def build_command(rect: Rect, screen: tuple[int, int], out: Path, show_cursor: bool,
                  encoder: str | None = None, fps: int = FPS) -> list[str]:
    crop = crop_values(rect, *screen)
    src = (f"gfxcapture=monitor_idx=0:max_framerate={fps}:capture_cursor={int(show_cursor)}:"
           f"display_border=0:" + ":".join(f"{k}={v}" for k, v in crop.items()) +
           ",hwdownload,format=bgra")
    return [ffmpeg.tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", src,
            "-fps_mode", "cfr", "-r", str(fps),
            *ffmpeg.encoder_args(encoder), "-pix_fmt", "yuv420p",
            str(out)]


class VideoSegment:
    """Um processo FFmpeg gravando a área até ``stop()``."""

    def __init__(self, rect: Rect, screen: tuple[int, int], out: Path, show_cursor: bool):
        self.out = Path(out)
        self.cmd = build_command(rect, screen, self.out, show_cursor)
        self.proc: subprocess.Popen | None = None
        self.stopped_at: float | None = None
        self.stderr_text = ""

    def start(self) -> None:
        self.proc = ffmpeg.popen(self.cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.PIPE)

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def request_stop(self) -> float:
        """Pede ao FFmpeg para finalizar (tecla 'q'). Retorna o instante do pedido."""
        self.stopped_at = time.perf_counter()
        if self.running():
            try:
                self.proc.stdin.write(b"q")
                self.proc.stdin.flush()
                self.proc.stdin.close()
            except OSError:
                pass
        return self.stopped_at

    def wait(self, timeout: float = 20) -> bool:
        """Espera o arquivo ser fechado. Retorna True se há vídeo utilizável."""
        if self.proc is None:
            return False
        try:
            _, err = self.proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            _, err = self.proc.communicate()
        self.stderr_text = (err or b"").decode("utf-8", "replace")
        return self.out.is_file() and self.out.stat().st_size > 1024
