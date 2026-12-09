"""Orquestrador da gravação: une vídeo (FFmpeg) e áudio (mic + sistema).

Máquina de estados::

    IDLE ──arm()──▶ ARMED ──start()──▶ RECORDING ⇄ PAUSED
                       │                     │
                       └──cancel()           └──stop()──▶ FINALIZING ──▶ IDLE
                                                         (sinal finished/failed)

* ``arm``      abre os dispositivos de áudio (durante a contagem 3-2-1).
* ``start``    inicia o 1º segmento.
* ``pause``    encerra o segmento atual (vídeo e áudio no mesmo instante).
* ``resume``   inicia um novo segmento.
* ``stop``     encerra e, numa thread, monta ``clip.mp4``:
               concatena os vídeos, mistura e alinha o áudio, e junta tudo.

A interface só conversa com esta classe e recebe notícias pelos sinais Qt.
"""

from __future__ import annotations

import shutil
import threading
import time
import wave
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from ..storage.folder_config import Rect
from . import ffmpeg
from .audio_capture import CHANNELS, SAMPLE_RATE, SOURCE_MIC, SOURCE_SYSTEM, AudioSource, mix_segment
from .video_capture import VideoSegment

TEMP_DIR_NAME = ".gravando"


class State(Enum):
    IDLE = "idle"
    ARMED = "armed"
    RECORDING = "recording"
    PAUSED = "paused"
    FINALIZING = "finalizing"


@dataclass
class _Segment:
    video: VideoSegment
    pcm: dict[str, Path] = field(default_factory=dict)
    started_at: float = 0.0
    ended_at: float | None = None


def temp_dir_for(folder: Path) -> Path:
    return Path(folder) / TEMP_DIR_NAME


class Recorder(QObject):
    state_changed = Signal(str)
    finished = Signal(str)        # caminho do clip.mp4 temporário
    failed = Signal(str)          # mensagem amigável
    warning = Signal(str)         # ex.: microfone não encontrado

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = State.IDLE
        self._tmp: Path | None = None
        self._sources: dict[str, AudioSource] = {}
        self._segments: list[_Segment] = []
        self._rect: Rect | None = None
        self._screen: tuple[int, int] = (0, 0)
        self._show_cursor = True
        self._muted = {SOURCE_MIC: False, SOURCE_SYSTEM: False}

    # ------------------------------------------------------------- estado
    def _set_state(self, st: State) -> None:
        self.state = st
        self.state_changed.emit(st.value)

    def elapsed(self) -> float:
        """Tempo efetivamente gravado (sem as pausas)."""
        now = time.perf_counter()
        return sum((s.ended_at or now) - s.started_at for s in self._segments)

    def is_muted(self, source: str) -> bool:
        return self._muted[source]

    def set_muted(self, source: str, muted: bool) -> None:
        self._muted[source] = muted
        if source in self._sources:
            self._sources[source].muted = muted

    # --------------------------------------------------------------- fluxo
    def arm(self, folder: Path, show_cursor: bool) -> None:
        if self.state != State.IDLE:
            raise RuntimeError("Já existe uma gravação em andamento.")
        self._tmp = temp_dir_for(folder)
        shutil.rmtree(self._tmp, ignore_errors=True)
        self._tmp.mkdir(parents=True)
        _hide(self._tmp)
        self._segments = []
        self._show_cursor = show_cursor
        self._muted = {SOURCE_MIC: False, SOURCE_SYSTEM: False}  # sempre começa com os dois ativos
        self._sources = {s: AudioSource(s) for s in (SOURCE_MIC, SOURCE_SYSTEM)}
        for src in self._sources.values():
            src.start()
        self._set_state(State.ARMED)

    def start(self, rect: Rect, screen: tuple[int, int]) -> None:
        if self.state != State.ARMED:
            raise RuntimeError("Gravação não preparada.")
        self._rect, self._screen = rect, screen
        for src in self._sources.values():
            src.ready.wait(timeout=3)
            if src.error:
                nome = "microfone" if src.source == SOURCE_MIC else "som do sistema"
                self.warning.emit(f"Não foi possível usar o {nome} ({src.error}). "
                                  f"A gravação continua sem ele.")
        self._begin_segment()
        self._set_state(State.RECORDING)

    def pause(self) -> None:
        if self.state == State.RECORDING:
            self._end_segment()
            self._set_state(State.PAUSED)

    def resume(self) -> None:
        if self.state == State.PAUSED:
            self._begin_segment()
            self._set_state(State.RECORDING)

    def stop(self) -> None:
        if self.state not in (State.RECORDING, State.PAUSED):
            return
        if self.state == State.RECORDING:
            self._end_segment()
        self._set_state(State.FINALIZING)
        threading.Thread(target=self._finalize, daemon=True, name="finalize").start()

    def cancel(self) -> None:
        """Aborta tudo (ex.: usuário cancelou na contagem) e apaga os temporários."""
        for seg in self._segments:
            if seg.ended_at is None:
                seg.video.request_stop()
            seg.video.wait(timeout=5)
        self._shutdown_audio()
        self.cleanup()
        self._set_state(State.IDLE)

    def cleanup(self) -> None:
        if self._tmp:
            shutil.rmtree(self._tmp, ignore_errors=True)
        self._segments = []

    # ----------------------------------------------------------- segmentos
    def _begin_segment(self) -> None:
        idx = len(self._segments)
        out = self._tmp / f"seg{idx:03d}.mkv"
        seg = _Segment(VideoSegment(self._rect, self._screen, out, self._show_cursor))
        for name, src in self._sources.items():
            seg.pcm[name] = self._tmp / f"seg{idx:03d}_{name}.pcm"
            src.begin_segment(seg.pcm[name])
        seg.video.start()
        seg.started_at = time.perf_counter()
        self._segments.append(seg)

    def _end_segment(self) -> None:
        seg = self._segments[-1]
        # áudio e vídeo param juntos: é a referência do alinhamento
        for src in self._sources.values():
            src.end_segment()
        seg.ended_at = seg.video.request_stop()

    def _shutdown_audio(self) -> None:
        for src in self._sources.values():
            src.shutdown()
        self._sources = {}

    # ---------------------------------------------------------- finalizar
    def _finalize(self) -> None:
        try:
            self._shutdown_audio()
            clip = self._build_clip()
        except Exception as exc:
            self._set_state(State.IDLE)
            self.failed.emit(str(exc))
            return
        self._set_state(State.IDLE)
        self.finished.emit(str(clip))

    def _build_clip(self) -> Path:
        tmp = self._tmp
        valid: list[tuple[_Segment, float]] = []
        last_err = ""
        for seg in self._segments:
            if seg.video.wait():
                dur = ffmpeg.probe(seg.video.out).duration
                if dur > 0.05:
                    valid.append((seg, dur))
            else:
                last_err = seg.video.stderr_text.strip()
        if not valid:
            detail = f"\n\nDetalhe técnico:\n{last_err[-500:]}" if last_err else ""
            raise RuntimeError("Nenhum vídeo foi gravado (a gravação foi curta demais ou a "
                               "captura de tela falhou)." + detail)

        # 1) vídeo: concatena os segmentos sem recodificar
        if len(valid) == 1:
            video = valid[0][0].video.out
        else:
            lst = tmp / "segmentos.txt"
            lst.write_text("".join(f"file '{s.video.out.name}'\n" for s, _ in valid), encoding="utf-8")
            video = tmp / "video.mkv"
            ffmpeg.run([ffmpeg.tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(video)])

        # 2) áudio: mistura mic + sistema de cada segmento, no tamanho exato do vídeo
        wav_path = tmp / "audio.wav"
        with wave.open(str(wav_path), "wb") as wav:
            wav.setnchannels(CHANNELS)
            wav.setsampwidth(2)
            wav.setframerate(SAMPLE_RATE)
            for seg, dur in valid:
                mix_segment(list(seg.pcm.values()), dur, wav)

        # 3) junta vídeo + áudio em MP4
        clip = tmp / "clip.mp4"
        ffmpeg.run([ffmpeg.tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
                    "-i", str(video), "-i", str(wav_path),
                    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(clip)])
        return clip


def _hide(path: Path) -> None:
    try:
        import ctypes

        ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x2)
    except Exception:
        pass
