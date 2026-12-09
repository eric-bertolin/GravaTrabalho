"""Seleção da área de gravação: desenhar retângulo e escolher janela."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QVBoxLayout, QWidget)

from ..storage.folder_config import Rect
from ..win32 import winapi
from .common import IconButton
from .overlays import dpr, phys_to_logical


class RegionSelector(QWidget):
    """Tela cheia escurecida: arraste para desenhar o retângulo; Esc cancela.

    Emite ``selected(Rect)`` em pixels FÍSICOS, ou ``cancelled``.
    """

    selected = Signal(object)
    cancelled = Signal()

    def __init__(self, current: Rect | None = None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_DeleteOnClose)
        screen = QGuiApplication.primaryScreen()
        self._shot = screen.grabWindow(0)  # foto da tela como fundo
        self.setGeometry(screen.geometry())
        self.setCursor(Qt.CrossCursor)
        self._start: QPoint | None = None
        self._end: QPoint | None = None
        self._current = phys_to_logical(current) if current else None

    def open(self) -> None:
        self.showFullScreen()
        self.activateWindow()
        self.setFocus()

    def _rect(self) -> QRect | None:
        if self._start is None or self._end is None:
            return None
        return QRect(self._start, self._end).normalized()

    def _phys(self, r: QRect) -> Rect:
        k = dpr()
        return Rect(round(r.x() * k), round(r.y() * k), round(r.width() * k), round(r.height() * k))

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self._cancel()
            return
        self._start = self._end = e.position().toPoint()
        self.update()

    def mouseMoveEvent(self, e):
        if self._start is not None:
            self._end = e.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, e):
        r = self._rect()
        if r is None or e.button() != Qt.LeftButton:
            return
        if r.width() < 40 or r.height() < 40:  # clique sem arrastar: ignora
            self._start = self._end = None
            self.update()
            return
        self.close()
        self.selected.emit(self._phys(r))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self._cancel()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and self._current is not None:
            self.close()
            self.selected.emit(self._phys(self._current))

    def _cancel(self):
        self.close()
        self.cancelled.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.drawPixmap(self.rect(), self._shot)
        p.fillRect(self.rect(), QColor(0, 0, 0, 110))
        r = self._rect()
        if r is None and self._current is not None:
            p.setPen(QPen(QColor(255, 255, 255, 180), 1, Qt.DashLine))
            p.drawRect(self._current)
        if r is not None:
            src = QRect(round(r.x() * self._shot.devicePixelRatio()), round(r.y() * self._shot.devicePixelRatio()),
                        round(r.width() * self._shot.devicePixelRatio()),
                        round(r.height() * self._shot.devicePixelRatio()))
            p.drawPixmap(r, self._shot, src)
            p.setPen(QPen(QColor("#e81123"), 2))
            p.drawRect(r)
            ph = self._phys(r)
            self._badge(p, QPoint(r.left(), max(0, r.top() - 30)), f"{ph.w} × {ph.h}")
        msg = ("Arraste para desenhar a área de gravação  •  Esc cancela"
               + ("  •  Enter mantém a área atual" if self._current is not None else ""))
        self._badge(p, QPoint(self.width() // 2, 24), msg, centered=True)

    def _badge(self, p: QPainter, pos: QPoint, text: str, centered: bool = False):
        f = QFont("Segoe UI")
        f.setPixelSize(14)
        p.setFont(f)
        w = p.fontMetrics().horizontalAdvance(text) + 20
        x = pos.x() - w // 2 if centered else pos.x()
        box = QRect(x, pos.y(), w, 26)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 20, 20, 220))
        p.drawRoundedRect(box, 6, 6)
        p.setPen(QColor("white"))
        p.drawText(box, Qt.AlignCenter, text)


class WindowPicker(QDialog):
    """Lista as janelas abertas para escolher qual gravar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Escolher janela")
        self.resize(560, 420)
        self.chosen: winapi.WindowInfo | None = None
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Escolha a janela que será gravada. A área gravada é a posição "
                             "da janela no momento em que a gravação começa."))
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(self.accept)
        lay.addWidget(self.list)
        row = QHBoxLayout()
        refresh = IconButton("refresh", "Atualizar lista")
        refresh.clicked.connect(self.populate)
        row.addWidget(refresh)
        row.addStretch()
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Usar esta janela")
        self.buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        row.addWidget(self.buttons)
        lay.addLayout(row)
        self.populate()

    def populate(self) -> None:
        self.list.clear()
        for w in winapi.list_windows():
            size = "minimizada" if w.minimized else f"{w.rect[2]}×{w.rect[3]}"
            item = QListWidgetItem(f"{w.title}\n    {w.exe or '?'} — {size}")
            item.setData(Qt.UserRole, w)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(self.list.count() > 0)

    def accept(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        self.chosen = item.data(Qt.UserRole)
        super().accept()
