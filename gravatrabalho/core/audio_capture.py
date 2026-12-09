"""Captura de áudio: microfone + som do sistema (loopback WASAPI), com mute.

Como funciona
-------------
* Cada fonte roda numa thread própria e fica aberta durante o clipe inteiro
  (abrir um dispositivo leva ~0,5 s; por isso ele é aberto já na contagem 3-2-1).
* Enquanto "gravando", cada bloco de 10 ms é escrito em um arquivo PCM bruto
  (int16, 48 kHz, estéreo) do segmento atual. Pausado = blocos descartados.
* Mute grava SILÊNCIO no lugar do som, para o tempo continuar correto.
* A mixagem das duas fontes e o alinhamento com o vídeo são feitos depois, em
  ``mix_segment`` (ver ``recorder.py``).
"""

from __future__ import annotations

import threading
import time
import warnings
from pathlib import Path

import numpy as np

SAMPLE_RATE = 48000
CHANNELS = 2
BLOCK = 480  # 10 ms

SOURCE_MIC = "mic"
SOURCE_SYSTEM = "system"


def _device(source: str):
    import soundcard as sc

    if source == SOURCE_MIC:
        return sc.default_microphone()
    speaker = sc.default_speaker()
    return sc.get_microphone(speaker.name, include_loopback=True)


class AudioSource(threading.Thread):
    """Grava uma fonte (microfone ou sistema) em arquivos PCM por segmento."""

    def __init__(self, source: str):
        super().__init__(daemon=True, name=f"audio-{source}")
        self.source = source
        self.muted = False
        self.error: str | None = None
        self.ready = threading.Event()
        self._stop_evt = threading.Event()
        self._lock = threading.Lock()
        self._file = None  # arquivo PCM do segmento atual (None = pausado)

    # ----------------------------------------------------- controle externo
    def begin_segment(self, path: Path) -> None:
        with self._lock:
            self._close_file()
            self._file = open(path, "wb")

    def end_segment(self) -> None:
        with self._lock:
            self._close_file()

    def shutdown(self) -> None:
        self._stop_evt.set()
        self.join(timeout=3)
        with self._lock:
            self._close_file()

    def _close_file(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None

    # ------------------------------------------------------------- thread
    def run(self) -> None:
        try:
            dev = _device(self.source)
            if dev is None:
                raise RuntimeError("dispositivo não encontrado")
            with warnings.catch_warnings():
                # "data discontinuity" acontece no loopback quando nada toca; é inofensivo.
                warnings.simplefilter("ignore")
                with dev.recorder(samplerate=SAMPLE_RATE, channels=CHANNELS, blocksize=BLOCK) as rec:
                    self.ready.set()
                    while not self._stop_evt.is_set():
                        data = rec.record(numframes=BLOCK)
                        self._write(data)
        except Exception as exc:  # dispositivo ausente/desconectado: continua sem esta fonte
            self.error = f"{type(exc).__name__}: {exc}"
            self.ready.set()
            self._fill_silence_until_stopped()

    def _write(self, data: np.ndarray) -> None:
        with self._lock:
            if self._file is None:
                return
            if self.muted:
                pcm = np.zeros((len(data), CHANNELS), dtype=np.int16)
            else:
                if data.ndim == 1:
                    data = data[:, None]
                if data.shape[1] == 1:
                    data = np.repeat(data, CHANNELS, axis=1)
                pcm = (np.clip(data[:, :CHANNELS], -1.0, 1.0) * 32767).astype(np.int16)
            self._file.write(pcm.tobytes())

    def _fill_silence_until_stopped(self) -> None:
        """Se o dispositivo falhar, mantém a linha do tempo com silêncio."""
        silence = np.zeros((BLOCK, CHANNELS), dtype=np.float32)
        next_t = time.perf_counter()
        while not self._stop_evt.is_set():
            self._write(silence)
            next_t += BLOCK / SAMPLE_RATE
            time.sleep(max(0.0, next_t - time.perf_counter()))


def _read_pcm(path: Path) -> np.ndarray:
    if not path.is_file() or path.stat().st_size == 0:
        return np.zeros((0, CHANNELS), dtype=np.int16)
    return np.memmap(path, dtype=np.int16, mode="r").reshape(-1, CHANNELS)


def _fit_to_length(pcm: np.ndarray, n: int) -> np.ndarray:
    """Alinha pelo FIM: corta o excesso do começo ou completa o começo com silêncio.

    O vídeo começa ~0,3 s depois do áudio (inicialização do FFmpeg), mas os dois
    param no mesmo instante; alinhar pelo fim deixa a sincronia correta.
    """
    if len(pcm) >= n:
        return pcm[len(pcm) - n:]
    pad = np.zeros((n - len(pcm), CHANNELS), dtype=pcm.dtype)
    return np.concatenate([pad, pcm])


def mix_segment(pcm_files: list[Path], video_duration: float, out_wav_handle) -> None:
    """Mistura as fontes de um segmento, no tamanho exato do vídeo, e acrescenta ao WAV."""
    n = int(round(video_duration * SAMPLE_RATE))
    if n <= 0:
        return
    chunk = SAMPLE_RATE * 10  # processa 10 s por vez (memória baixa em gravações longas)
    sources = [_fit_to_length(_read_pcm(p), n) for p in pcm_files]
    for start in range(0, n, chunk):
        acc = np.zeros((min(chunk, n - start), CHANNELS), dtype=np.int32)
        for src in sources:
            acc += src[start:start + len(acc)]
        out_wav_handle.writeframes(np.clip(acc, -32768, 32767).astype(np.int16).tobytes())
    del sources
