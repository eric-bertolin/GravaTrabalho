"""Configurações globais do aplicativo (valem para todas as pastas).

Ficam em ``%APPDATA%\\GravaTrabalho\\settings.json``:
* ``root_folder``  – pasta raiz onde ficam as pastas de trabalho;
* ``last_folder``  – última pasta de trabalho usada (reaberta ao iniciar).
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from .. import APP_NAME


def settings_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / APP_NAME


def default_root_folder() -> Path:
    """``Documentos\\GravaTrabalho`` (respeita Documentos redirecionado pelo OneDrive)."""
    try:
        from PySide6.QtCore import QStandardPaths

        docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        if docs:
            return Path(docs) / APP_NAME
    except Exception:  # pragma: no cover - sem Qt (ex.: testes)
        pass
    return Path.home() / "Documents" / APP_NAME


@dataclass
class AppSettings:
    root_folder: str = ""
    last_folder: str = ""

    @classmethod
    def load(cls, path: Path | None = None) -> "AppSettings":
        path = path or settings_dir() / "settings.json"
        s = cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            s.root_folder = str(data.get("root_folder", ""))
            s.last_folder = str(data.get("last_folder", ""))
        except (OSError, ValueError):
            pass
        if not s.root_folder:
            s.root_folder = str(default_root_folder())
        return s

    def save(self, path: Path | None = None) -> None:
        path = path or settings_dir() / "settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
