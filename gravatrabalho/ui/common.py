"""Peças de interface reutilizadas: ícones, chave liga/desliga, popups, exclusão de captura."""

from __future__ import annotations

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter
from PySide6.QtWidgets import QAbstractButton, QMessageBox, QPushButton, QWidget

from ..win32 import winapi

# Glifos da fonte de ícones do Windows 11 (Segoe Fluent Icons / Segoe MDL2 Assets).
ICON = {
    "play": "",
    "pause": "",
    "stop": "",
    "mic": "",
    "mic_off": "",
    "volume": "",
    "mute": "",
    "record": "",
    "folder": "",
    "add": "",
    "delete": "",
    "merge": "",
    "screen": "",
    "window": "",
    "region": "",
    "refresh": "",
    "save": "",
    "drag": "",
}


def icon_font(size: int = 14) -> QFont:
    families = QFontDatabase.families()
    for fam in ("Segoe Fluent Icons", "Segoe MDL2 Assets"):
        if fam in families:
            f = QFont(fam)
            f.setPixelSize(size)
            return f
    f = QFont()
    f.setPixelSize(size)
    return f


def icon_label(name: str, text: str = "") -> str:
    """Rótulo com ícone; use em botões cuja fonte de ícone é configurada à parte."""
    return ICON[name] + (f"  {text}" if text else "")


class IconButton(QPushButton):
    """Botão com ícone (fonte de ícones) seguido de texto opcional."""

    def __init__(self, icon: str, text: str = "", parent=None, icon_size: int = 16):
        super().__init__(parent)
        self._icon = icon
        self._icon_size = icon_size
        self.setText(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(34)

    def set_icon(self, icon: str) -> None:
        self._icon = icon
        self.update()

    def sizeHint(self) -> QSize:
        s = super().sizeHint()
        return QSize(s.width() + self._icon_size + 10, max(s.height(), 34))

    def paintEvent(self, event):
        text = self.text()
        self.setText("")
        super().paintEvent(event)
        self.setText(text)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = self.palette().buttonText().color()
        if not self.isEnabled():
            color.setAlpha(110)
        p.setPen(color)
        fm_text = self.fontMetrics()
        icon_w = self._icon_size + (8 if text else 0)
        total = icon_w + (fm_text.horizontalAdvance(text) if text else 0)
        x = (self.width() - total) / 2
        p.setFont(icon_font(self._icon_size))
        p.drawText(QRectF(x, 0, self._icon_size, self.height()), Qt.AlignCenter, ICON[self._icon])
        if text:
            p.setFont(self.font())
            p.drawText(QRectF(x + icon_w, 0, total - icon_w + 2, self.height()),
                       Qt.AlignVCenter | Qt.AlignLeft, text)


class ToggleSwitch(QAbstractButton):
    """Chave estilo Windows 11 (o "slider" liga/desliga)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self._pos = 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.InOutCubic)
        self.toggled.connect(self._animate)

    def sizeHint(self) -> QSize:
        return QSize(44, 22)

    def _get_knob(self) -> float:
        return self._pos

    def _set_knob(self, v: float) -> None:
        self._pos = v
        self.update()

    knob = Property(float, _get_knob, _set_knob)

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def setChecked(self, checked: bool) -> None:  # noqa: N802 (API Qt)
        super().setChecked(checked)
        self._anim.stop()
        self._set_knob(1.0 if checked else 0.0)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 1, 42, 20)
        on = QColor("#0067c0")
        off = QColor("#8a8a8a")
        if self._pos > 0.5:
            p.setBrush(on)
            p.setPen(Qt.NoPen)
        else:
            p.setBrush(Qt.NoBrush)
            p.setPen(off)
        p.drawRoundedRect(r, 10, 10)
        d = 12 + 2 * (1 if self.underMouse() else 0)
        x = 5 + self._pos * (42 - 10 - d) + (12 - d) / 2 + 1
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("white") if self._pos > 0.5 else off)
        p.drawEllipse(QRectF(x, 11 - d / 2, d, d))


def exclude_from_capture(widget: QWidget) -> None:
    """Esconde a janela de qualquer gravação de tela (continua visível para o usuário)."""
    try:
        winapi.exclude_from_capture(int(widget.winId()), True)
    except Exception:
        pass


# ------------------------------------------------------------------ popups
def ask(parent, title: str, text: str, buttons: list[tuple[str, str]], default: int = 0,
        icon=QMessageBox.Question, details: str = "") -> int:
    """Popup com botões personalizados. ``buttons`` = [(texto, papel)], papel em
    {"accept", "reject", "destructive", "action"}. Retorna o índice clicado (-1 = fechado)."""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(icon)
    box.setText(text)
    if details:
        box.setInformativeText(details)
    roles = {"accept": QMessageBox.AcceptRole, "reject": QMessageBox.RejectRole,
             "destructive": QMessageBox.DestructiveRole, "action": QMessageBox.ActionRole}
    created = []
    for label, role in buttons:
        b = box.addButton(label, roles[role])
        if role == "destructive":
            b.setStyleSheet("QPushButton { background:#c42b1c; color:white; border:none;"
                            " border-radius:4px; padding:6px 16px; }"
                            "QPushButton:hover { background:#d13b2c; }")
        created.append(b)
    box.setDefaultButton(created[default])
    for label, role in buttons:
        if role == "reject":
            box.setEscapeButton(created[[r for _, r in buttons].index("reject")])
            break
    box.exec()
    clicked = box.clickedButton()
    return created.index(clicked) if clicked in created else -1


def info(parent, title: str, text: str) -> None:
    QMessageBox.information(parent, title, text)


def error(parent, title: str, text: str) -> None:
    QMessageBox.critical(parent, title, text)
