"""Configuração salva dentro de cada pasta de trabalho (``.gravatrabalho.json``).

Guarda o que o usuário não quer refazer a cada gravação:
área de gravação (tela inteira / janela / retângulo), opções do mouse e a
resolução do vídeo final. O arquivo fica oculto dentro da própria pasta, então
copiar a pasta para outro lugar leva as configurações junto.
"""

from __future__ import annotations

import ctypes
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

CONFIG_NAME = ".gravatrabalho.json"

MODE_SCREEN = "screen"
MODE_WINDOW = "window"
MODE_REGION = "region"
MODES = (MODE_SCREEN, MODE_WINDOW, MODE_REGION)

RESOLUTIONS = {
    "1280x720": "HD 720p (1280×720)",
    "1920x1080": "Full HD 1080p (1920×1080)",
    "2560x1440": "QHD 1440p (2560×1440)",
    "3840x2160": "4K 2160p (3840×2160)",
}
DEFAULT_RESOLUTION = "1920x1080"


@dataclass
class Rect:
    """Retângulo em pixels FÍSICOS da tela (já considerando a escala do Windows)."""

    x: int
    y: int
    w: int
    h: int

    def to_tuple(self) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.w, self.h)


@dataclass
class WindowRef:
    """Como reencontrar a janela escolhida em uma próxima gravação."""

    title: str = ""
    exe: str = ""
    class_name: str = ""


@dataclass
class FolderConfig:
    mode: str = MODE_SCREEN
    region: Rect | None = None          # usado no modo retângulo
    window: WindowRef | None = None     # usado no modo janela
    last_window_rect: Rect | None = None  # área da janela na última gravação finalizada
    show_cursor: bool = True
    highlight_clicks: bool = False
    output_resolution: str = DEFAULT_RESOLUTION
    extra: dict = field(default_factory=dict)  # reservado para versões futuras

    # ------------------------------------------------------------------ I/O
    @classmethod
    def load(cls, folder: Path | str) -> "FolderConfig":
        path = Path(folder) / CONFIG_NAME
        if not path.is_file():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        return cls.from_dict(data)

    def save(self, folder: Path | str) -> None:
        path = Path(folder) / CONFIG_NAME
        if path.exists():
            _set_hidden(path, False)  # o Windows não deixa sobrescrever arquivo oculto
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        _set_hidden(path, True)

    # ------------------------------------------------------------ conversão
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "FolderConfig":
        cfg = cls()
        mode = data.get("mode")
        if mode in MODES:
            cfg.mode = mode
        cfg.region = _rect(data.get("region"))
        cfg.last_window_rect = _rect(data.get("last_window_rect"))
        win = data.get("window")
        if isinstance(win, dict):
            cfg.window = WindowRef(
                title=str(win.get("title", "")),
                exe=str(win.get("exe", "")),
                class_name=str(win.get("class_name", "")),
            )
        cfg.show_cursor = bool(data.get("show_cursor", True))
        cfg.highlight_clicks = bool(data.get("highlight_clicks", False))
        res = data.get("output_resolution")
        if res in RESOLUTIONS:
            cfg.output_resolution = res
        if isinstance(data.get("extra"), dict):
            cfg.extra = data["extra"]
        return cfg

    @property
    def output_size(self) -> tuple[int, int]:
        w, h = self.output_resolution.split("x")
        return int(w), int(h)


def _rect(value) -> Rect | None:
    if not isinstance(value, dict):
        return None
    try:
        r = Rect(int(value["x"]), int(value["y"]), int(value["w"]), int(value["h"]))
    except (KeyError, TypeError, ValueError):
        return None
    return r if r.w > 0 and r.h > 0 else None


def _set_hidden(path: Path, hidden: bool) -> None:
    if sys.platform != "win32":
        return
    FILE_ATTRIBUTE_HIDDEN = 0x2
    FILE_ATTRIBUTE_NORMAL = 0x80
    ctypes.windll.kernel32.SetFileAttributesW(
        str(path), FILE_ATTRIBUTE_HIDDEN if hidden else FILE_ATTRIBUTE_NORMAL
    )
