"""Barra flutuante de controles durante a gravação.

Aparece só para o usuário (excluída da captura) e pode ser arrastada pela
alça à esquerda. Botões com símbolos conhecidos:

    ⠿  ● 00:12   ⏸/▶   ⏹   🎤   🔊
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QWidget

from .common import ICON, exclude_from_capture, icon_font

BAR_STYLE = """
#bar { background: rgba(32,32,32,235); border-radius: 12px; }
QToolButton { color: white; background: transparent; border: none; border-radius: 8px;
              min-width: 38px; min-height: 38px; }
QToolButton:hover { background: rgba(255,255,255,40); }
QToolButton:pressed { background: rgba(255,255,255,70); }
QToolButton[off="true"] { color: #ff6b5e; }
QToolButton#stop { color: #ff6b5e; }
QLabel#time { color: white; font: 600 15px 'Segoe UI'; min-width: 64px; }
QLabel#grip { color: rgba(255,255,255,120); }
"""


class _Dot(QWidget):
    """Bolinha vermelha piscando (gravando) ou amarela fixa (pausado)."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(14, 14)
        self.paused = False
        self._on = True
        self._t = QTimer(self, interval=600, timeout=self._blink)
        self._t.start()

    def _blink(self):
        self._on = not self._on if not self.paused else True
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor("#f2a900") if self.paused else QColor("#e81123")
        if not self.paused and not self._on:
            c.setAlpha(70)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(QRectF(2, 2, 10, 10))


class ControlBar(QWidget):
    pause_clicked = Signal()
    resume_clicked = Signal()
    stop_clicked = Signal()
    mic_toggled = Signal(bool)      # True = mutado
    system_toggled = Signal(bool)   # True = mutado

    def __init__(self, elapsed_fn):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self._elapsed = elapsed_fn
        self._paused = False
        self._mic_muted = False
        self._sys_muted = False
        self._drag: QPoint | None = None

        bg = QWidget(self)
        bg.setObjectName("bar")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(bg)
        lay = QHBoxLayout(bg)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)
        self.setStyleSheet(BAR_STYLE)

        grip = QLabel(ICON["drag"])
        grip.setObjectName("grip")
        grip.setFont(icon_font(14))
        grip.setCursor(Qt.SizeAllCursor)
        grip.setToolTip("Arraste para mover")
        lay.addWidget(grip)
        self.dot = _Dot()
        lay.addWidget(self.dot)
        self.time = QLabel("00:00")
        self.time.setObjectName("time")
        lay.addWidget(self.time)

        self.btn_pause = self._button("pause", "Pausar")
        self.btn_stop = self._button("stop", "Parar")
        self.btn_stop.setObjectName("stop")
        self.btn_mic = self._button("mic", "Microfone ligado (clique para mutar)")
        self.btn_sys = self._button("volume", "Som do sistema ligado (clique para mutar)")
        for b in (self.btn_pause, self.btn_stop):
            lay.addWidget(b)
        sep = QWidget()
        sep.setFixedSize(1, 24)
        sep.setStyleSheet("background: rgba(255,255,255,60);")
        lay.addWidget(sep)
        lay.addWidget(self.btn_mic)
        lay.addWidget(self.btn_sys)

        self.btn_pause.clicked.connect(self._on_pause)
        self.btn_stop.clicked.connect(self.stop_clicked)
        self.btn_mic.clicked.connect(self._on_mic)
        self.btn_sys.clicked.connect(self._on_sys)

        self._clock = QTimer(self, interval=200, timeout=self._update_time)

    def _button(self, icon: str, tip: str) -> QToolButton:
        b = QToolButton()
        b.setText(ICON[icon])
        b.setFont(icon_font(18))
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        b.setFocusPolicy(Qt.NoFocus)
        return b

    # -------------------------------------------------------------- público
    def show_at_top(self) -> None:
        self.adjustSize()
        geo = QGuiApplication.primaryScreen().availableGeometry()
        self.move(geo.center().x() - self.width() // 2, geo.top() + 12)
        self.show()
        exclude_from_capture(self)
        self._clock.start()
        self._update_time()

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        self.dot.paused = paused
        self.dot.update()
        self.btn_pause.setText(ICON["play"] if paused else ICON["pause"])
        self.btn_pause.setToolTip("Retomar" if paused else "Pausar")

    def set_busy(self, text: str) -> None:
        self._clock.stop()
        self.time.setText(text)
        for b in (self.btn_pause, self.btn_stop, self.btn_mic, self.btn_sys):
            b.setEnabled(False)

    # ------------------------------------------------------------- eventos
    def _on_pause(self):
        (self.resume_clicked if self._paused else self.pause_clicked).emit()

    def _on_mic(self):
        self._mic_muted = not self._mic_muted
        self._style_toggle(self.btn_mic, self._mic_muted, "mic", "mic_off", "Microfone")
        self.mic_toggled.emit(self._mic_muted)

    def _on_sys(self):
        self._sys_muted = not self._sys_muted
        self._style_toggle(self.btn_sys, self._sys_muted, "volume", "mute", "Som do sistema")
        self.system_toggled.emit(self._sys_muted)

    def _style_toggle(self, b: QToolButton, muted: bool, on: str, off: str, name: str):
        b.setText(ICON[off] if muted else ICON[on])
        b.setProperty("off", muted)
        b.setToolTip(f"{name} mutado (clique para ativar)" if muted else
                     f"{name} ligado (clique para mutar)")
        b.style().unpolish(b)
        b.style().polish(b)

    def _update_time(self):
        s = int(self._elapsed())
        h, rem = divmod(s, 3600)
        m, sec = divmod(rem, 60)
        self.time.setText(f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}")

    # arrastar a barra
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _):
        self._drag = None

    def closeEvent(self, e):
        self._clock.stop()
        super().closeEvent(e)
