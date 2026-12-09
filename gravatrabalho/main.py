"""Ponto de entrada: ``python -m gravatrabalho``."""

from __future__ import annotations

import sys
import traceback

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMessageBox

from . import APP_NAME


def app_icon() -> QIcon:
    """Ícone desenhado em código: quadrado escuro com um ponto vermelho de gravação."""
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#202020"))
        p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.22, size * 0.22)
        p.setBrush(QColor("#e81123"))
        r = size * 0.27
        p.drawEllipse(QRectF(size / 2 - r, size / 2 - r, 2 * r, 2 * r))
        p.end()
        icon.addPixmap(pm)
    return icon


def _excepthook(exc_type, exc, tb):
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    sys.__stderr__ and sys.__stderr__.write(text)
    if QApplication.instance():
        QMessageBox.critical(None, "Erro inesperado", f"{exc}\n\n{text[-1500:]}")


def main() -> int:
    import os

    os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia*=false")
    os.environ.setdefault("QT_FFMPEG_DEBUG", "0")
    if sys.platform == "win32":
        import ctypes

        # faz o Windows mostrar o ícone próprio na barra de tarefas
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GravaTrabalho.App")
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(app_icon())
    font = QFont("Segoe UI")
    font.setPointSize(10)
    app.setFont(font)
    sys.excepthook = _excepthook

    from .ui.main_window import MainWindow

    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
