"""Gera assets/icon.ico a partir do ícone desenhado em gravatrabalho/main.py."""
import sys
from pathlib import Path

from PySide6.QtGui import QGuiApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gravatrabalho.main import app_icon  # noqa: E402

app = QGuiApplication([])
out = Path(__file__).resolve().parents[1] / "assets" / "icon.ico"
out.parent.mkdir(exist_ok=True)
ok = app_icon().pixmap(256, 256).save(str(out), "ICO")
print(("ícone gerado: " if ok else "FALHA ao gerar ícone: ") + str(out))
