"""Popup exibido ao parar uma gravação: assistir, escolher o número e Salvar/Descartar."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QSlider, QSpinBox, QToolButton,
                               QVBoxLayout)

from ..storage import clip_naming
from .common import ICON, IconButton, icon_font

SAVE = 1
DISCARD = 2


def _fmt(ms: int) -> str:
    s = max(0, ms) // 1000
    return f"{s // 60:02d}:{s % 60:02d}"


class SaveDialog(QDialog):
    def __init__(self, clip: Path, folder: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Gravação concluída")
        self.setWindowFlag(Qt.WindowCloseButtonHint, False)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.resize(760, 560)
        self.clip = Path(clip)
        self.folder = Path(folder)
        self.choice = 0
        self.number = clip_naming.next_number(self.folder)

        lay = QVBoxLayout(self)

        # ---------- player
        frame = QFrame()
        frame.setStyleSheet("QFrame { background: black; border-radius: 6px; }")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(0, 0, 0, 0)
        self.video = QVideoWidget()
        self.video.setMinimumHeight(320)
        fl.addWidget(self.video)
        lay.addWidget(frame, 1)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.player.setSource(QUrl.fromLocalFile(str(self.clip)))
        # mostra o 1º quadro: toca sem som e pausa assim que o vídeo começa
        self._priming = True
        self.audio.setMuted(True)
        self.player.positionChanged.connect(self._end_priming)
        self.player.play()

        ctrl = QHBoxLayout()
        self.btn_play = QToolButton()
        self.btn_play.setFont(icon_font(16))
        self.btn_play.setText(ICON["play"])
        self.btn_play.setToolTip("Assistir / pausar")
        self.btn_play.clicked.connect(self._toggle_play)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.sliderMoved.connect(self.player.setPosition)
        self.lbl_time = QLabel("00:00 / 00:00")
        ctrl.addWidget(self.btn_play)
        ctrl.addWidget(self.slider, 1)
        ctrl.addWidget(self.lbl_time)
        lay.addLayout(ctrl)
        self.player.durationChanged.connect(self._on_duration)
        self.player.positionChanged.connect(self._on_position)
        self.player.playbackStateChanged.connect(
            lambda st: self.btn_play.setText(ICON["pause"] if st == QMediaPlayer.PlayingState else ICON["play"]))

        # ---------- número
        num = QHBoxLayout()
        num.addWidget(QLabel("Número do vídeo:"))
        self.spin = QSpinBox()
        self.spin.setRange(1, 9999)
        self.spin.setValue(self.number)
        self.spin.setMinimumWidth(90)
        self.spin.valueChanged.connect(self._update_hint)
        num.addWidget(self.spin)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        num.addWidget(self.hint, 1)
        lay.addLayout(num)

        # ---------- botões
        row = QHBoxLayout()
        self.btn_discard = IconButton("delete", "Descartar (Lixeira)")
        self.btn_discard.setStyleSheet("QPushButton { color: #c42b1c; }")
        self.btn_save = IconButton("save", "Salvar")
        self.btn_save.setDefault(True)
        self.btn_save.setStyleSheet(
            "QPushButton { background:#0067c0; color:white; border:none; border-radius:4px;"
            " padding:6px 22px; } QPushButton:hover { background:#1975c5; }")
        self.btn_discard.clicked.connect(lambda: self._finish(DISCARD))
        self.btn_save.clicked.connect(lambda: self._finish(SAVE))
        row.addWidget(self.btn_discard)
        row.addStretch()
        row.addWidget(self.btn_save)
        lay.addLayout(row)
        self._update_hint()

    # ------------------------------------------------------------ player
    def _end_priming(self, pos):
        if self._priming and pos > 0:
            self._priming = False
            self.player.pause()
            self.player.setPosition(0)
            self.audio.setMuted(False)

    def _toggle_play(self):
        if self._priming:
            self._priming = False
            self.audio.setMuted(False)
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _on_duration(self, d):
        self.slider.setRange(0, d)
        self._on_position(self.player.position())

    def _on_position(self, p):
        if not self.slider.isSliderDown():
            self.slider.setValue(p)
        self.lbl_time.setText(f"{_fmt(p)} / {_fmt(self.player.duration())}")

    # ----------------------------------------------------------- número
    def _update_hint(self):
        n = self.spin.value()
        name = clip_naming.clip_filename(n)
        shifts = clip_naming.shift_plan(self.folder, n)
        if shifts:
            moved = ", ".join(f"{a.stem}→{b.stem}" for a, b in shifts)
            self.hint.setText(f"Será salvo como <b>{name}</b>. Já existe um vídeo {n}: "
                              f"os seguintes serão renumerados ({moved}).")
        else:
            self.hint.setText(f"Será salvo como <b>{name}</b>.")

    # ------------------------------------------------------------ saída
    def _finish(self, choice: int):
        self.choice = choice
        self.number = self.spin.value()
        self.release_file()
        self.accept()

    def release_file(self):
        """O player segura o arquivo aberto; é preciso soltá-lo antes de mover/apagar."""
        self.player.stop()
        self.player.setSource(QUrl())

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:  # obriga a escolher Salvar ou Descartar
            return
        super().keyPressEvent(e)

    def reject(self):
        pass
