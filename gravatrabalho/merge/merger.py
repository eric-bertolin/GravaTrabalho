"""Junta todos os clipes da pasta em um único vídeo final.

Para que o resultado seja consistente, CADA clipe é normalizado:

* escala: aumenta/diminui o máximo possível para caber na resolução escolhida,
  SEM distorcer (``force_original_aspect_ratio=decrease``);
* barras pretas completam o que faltar (``pad``), centralizando a imagem;
* 30 fps, pixels quadrados (``setsar=1``), cor yuv420p;
* áudio 48 kHz estéreo (clipe sem áudio recebe silêncio).

Depois o filtro ``concat`` cola tudo na ordem numérica dos arquivos.
O vídeo é gravado primeiro com nome temporário e só é renomeado no fim, para
nunca deixar um arquivo final pela metade.
"""

from __future__ import annotations

import os
import subprocess
import threading
from pathlib import Path
from typing import Callable

from ..core import ffmpeg
from ..storage.clip_naming import list_clips

FINAL_DIR = "final"
FPS = 30


def final_path(folder: Path) -> Path:
    folder = Path(folder)
    return folder / FINAL_DIR / f"{folder.name}.mp4"


def alternative_path(path: Path) -> Path:
    """``Nome.mp4`` -> ``Nome (2).mp4`` -> ``Nome (3).mp4`` ..."""
    i = 2
    while True:
        cand = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not cand.exists():
            return cand
        i += 1


def build_filter(infos: list[ffmpeg.MediaInfo], width: int, height: int) -> str:
    parts = []
    for i, info in enumerate(infos):
        parts.append(
            f"[{i}:v:0]scale={width}:{height}:force_original_aspect_ratio=decrease:"
            f"force_divisible_by=2:flags=lanczos,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,"
            f"setsar=1,fps={FPS},format=yuv420p[v{i}]"
        )
        if info.has_audio:
            parts.append(f"[{i}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]")
        else:
            parts.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={info.duration:.3f}[a{i}]")
    streams = "".join(f"[v{i}][a{i}]" for i in range(len(infos)))
    parts.append(f"{streams}concat=n={len(infos)}:v=1:a=1[vout][aout]")
    return ";".join(parts)


def build_command(clips: list[Path], infos: list[ffmpeg.MediaInfo], width: int, height: int,
                  out: Path, encoder: str | None = None) -> list[str]:
    cmd = [ffmpeg.tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-nostdin"]
    for c in clips:
        cmd += ["-i", str(c)]
    cmd += ["-filter_complex", build_filter(infos, width, height),
            "-map", "[vout]", "-map", "[aout]",
            *ffmpeg.encoder_args(encoder), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            "-progress", "pipe:1", "-stats_period", "0.5", str(out)]
    return cmd


class MergeJob:
    """Executa a junção numa thread; informa progresso (0–1) por callback."""

    def __init__(self, folder: Path, size: tuple[int, int], out: Path,
                 on_progress: Callable[[float], None], on_done: Callable[[str | None, str | None], None]):
        self.folder = Path(folder)
        self.size = size
        self.out = Path(out)
        self.on_progress = on_progress
        self.on_done = on_done  # (caminho_final, erro)
        self._proc: subprocess.Popen | None = None
        self._cancelled = False

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True, name="merge").start()

    def cancel(self) -> None:
        self._cancelled = True
        if self._proc and self._proc.poll() is None:
            self._proc.kill()

    def _run(self) -> None:
        tmp = self.out.with_name(f".{self.out.stem}.parcial.mp4")
        try:
            clips = [c.path for c in list_clips(self.folder)]
            if not clips:
                raise RuntimeError("A pasta não tem clipes para juntar.")
            infos = [ffmpeg.probe(c) for c in clips]
            total = sum(i.duration for i in infos) or 1.0
            self.out.parent.mkdir(parents=True, exist_ok=True)
            cmd = build_command(clips, infos, *self.size, tmp)
            self._proc = ffmpeg.popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                      stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                                      errors="replace")
            err_lines: list[str] = []
            t = threading.Thread(target=lambda: err_lines.extend(self._proc.stderr), daemon=True)
            t.start()
            for line in self._proc.stdout:
                key, _, val = line.strip().partition("=")
                if key == "out_time_us" and val.isdigit():
                    self.on_progress(min(1.0, int(val) / 1e6 / total))
            self._proc.wait()
            t.join(timeout=2)
            if self._cancelled:
                raise _Cancelled()
            if self._proc.returncode != 0:
                raise RuntimeError("O FFmpeg falhou ao juntar os vídeos:\n" + "".join(err_lines[-8:]))
            os.replace(tmp, self.out)
            self.on_progress(1.0)
            self.on_done(str(self.out), None)
        except _Cancelled:
            tmp.unlink(missing_ok=True)
            self.on_done(None, None)
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            self.on_done(None, str(exc))


class _Cancelled(Exception):
    pass
