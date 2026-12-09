"""Janelas transparentes sobre a tela durante a gravação.

* ``CountdownOverlay`` – contagem 3-2-1 (fora da gravação; clique cancela).
                         Não rouba o foco: a janela que será gravada continua ativa.
* ``AreaBorder``       – moldura vermelha mostrando o que está sendo gravado
                         (fora da gravação, não bloqueia cliques).
* ``ClickHighlighter`` – círculo animado a cada clique (APARECE na gravação,
                         de propósito).

Coordenadas: o Qt trabalha em pixels LÓGICOS (com escala 125 %, 1920 px físicos
viram 1536 lógicos). ``phys_to_logical`` faz a conversão.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..storage.folder_config import Rect
from .common import exclude_from_capture

OVERLAY_FLAGS = (Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                 | Qt.WindowDoesNotAcceptFocus)


def dpr() -> float:
    return QGuiApplication.primaryScreen().devicePixelRatio()


def phys_to_logical(r: Rect) -> QRect:
    k = dpr()
    return QRect(round(r.x / k), round(r.y / k), round(r.w / k), round(r.h / k))


class CountdownOverlay(QWidget):
    finished = Signal()
    cancelled = Signal()

    def __init__(self, area: Rect, seconds: int = 3):
        super().__init__(None, OVERLAY_FLAGS)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setCursor(Qt.PointingHandCursor)
        self._n = seconds
        size = 220
        center = phys_to_logical(area).center()
        self.setGeometry(center.x() - size // 2, center.y() - size // 2, size, size + 40)
        self._timer = QTimer(self, interval=1000, timeout=self._tick)

    def start(self) -> None:
        self.show()
        exclude_from_capture(self)
        self._timer.start()

    def _tick(self) -> None:
        self._n -= 1
        if self._n <= 0:
            self._timer.stop()
            self.close()
            self.finished.emit()
        else:
            self.update()

    def mousePressEvent(self, _e):
        self._timer.stop()
        self.close()
        self.cancelled.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.width()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 20, 20, 200))
        p.drawEllipse(QRectF(10, 10, s - 20, s - 20))
        p.setPen(QColor("white"))
        f = QFont("Segoe UI", 1, QFont.DemiBold)
        f.setPixelSize(110)
        p.setFont(f)
        p.drawText(QRectF(0, 0, s, s), Qt.AlignCenter, str(self._n))
        f.setPixelSize(13)
        f.setWeight(QFont.Normal)
        p.setFont(f)
        p.setPen(QColor(255, 255, 255, 230))
        p.setBrush(QColor(20, 20, 20, 200))
        hint = QRectF(s / 2 - 70, s + 6, 140, 26)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(hint, 13, 13)
        p.setPen(QColor("white"))
        p.drawText(hint, Qt.AlignCenter, "Clique para cancelar")


class AreaBorder(QWidget):
    """Moldura em volta da área gravada. Some da gravação e deixa os cliques passarem."""

    def __init__(self, area: Rect):
        super().__init__(None, OVERLAY_FLAGS | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setGeometry(phys_to_logical(area))
        self.paused = False

    def show_excluded(self) -> None:
        self.show()
        exclude_from_capture(self)

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        color = QColor("#f2a900") if self.paused else QColor("#e81123")
        pen = QPen(color, 3)
        if self.paused:
            pen.setStyle(Qt.DashLine)
        p.setPen(pen)
        p.drawRect(self.rect().adjusted(1, 1, -2, -2))


class _Ripple(QWidget):
    SIZE = 56

    def __init__(self, pos: QPoint):
        super().__init__(None, OVERLAY_FLAGS | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        s = self.SIZE
        self.setGeometry(pos.x() - s // 2, pos.y() - s // 2, s, s)
        self._t = 0.0
        self._anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._anim.setDuration(450)
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.setEasingCurve(QEasingCurve.InQuad)
        self._anim.valueChanged.connect(self._step)
        self._anim.finished.connect(self.close)

    def _step(self, v):
        self._t = 1.0 - float(v)
        self.update()

    def pop(self) -> None:
        self.show()
        self._anim.start()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.SIZE
        r = 10 + self._t * (s / 2 - 12)
        p.setPen(QPen(QColor(255, 200, 0, 230), 3))
        p.setBrush(QColor(255, 200, 0, 90))
        p.drawEllipse(QRectF(s / 2 - r, s / 2 - r, 2 * r, 2 * r))


class ClickHighlighter(QWidget):
    """Escuta cliques do mouse no sistema todo (pynput) e desenha um círculo."""

    clicked = Signal()

    def __init__(self):
        super().__init__()
        self._listener = None
        self.clicked.connect(self._show_ripple)  # sinal: thread do pynput -> thread da interface

    def start(self) -> None:
        from pynput import mouse

        def on_click(_x, _y, _button, pressed):
            if pressed:
                self.clicked.emit()

        self._listener = mouse.Listener(on_click=on_click)
        self._listener.start()

    def stop(self) -> None:
        if self._listener:
            self._listener.stop()
            self._listener = None

    def _show_ripple(self) -> None:
        _Ripple(QCursor.pos()).pop()
