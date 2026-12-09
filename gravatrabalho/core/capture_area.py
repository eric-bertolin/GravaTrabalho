"""Transforma a configuração da pasta (tela inteira / janela / retângulo) em um
retângulo concreto de pixels físicos para a gravação.

Decisão de projeto: a área é calculada UMA vez, ao apertar Gravar, e fica fixa
durante todo o clipe (mesmo que a janela seja movida). Isso evita que a gravação
quebre se a janela for redimensionada; diferenças de tamanho entre clipes são
resolvidas na hora de juntar.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..storage.folder_config import MODE_REGION, MODE_SCREEN, MODE_WINDOW, FolderConfig, Rect

MIN_SIZE = 64


class AreaError(Exception):
    """Erro com mensagem amigável para o usuário."""


class WindowNotFound(AreaError):
    pass


@dataclass
class ResolvedArea:
    rect: Rect          # área final (pares, dentro da tela)
    description: str    # texto para a interface
    hwnd: int = 0       # janela (modo janela) para trazer à frente


def normalize(rect: Rect, screen_w: int, screen_h: int) -> Rect:
    """Recorta o retângulo à tela e arredonda para números pares (exigência do H.264)."""
    x1 = max(0, min(rect.x, screen_w))
    y1 = max(0, min(rect.y, screen_h))
    x2 = max(0, min(rect.x + rect.w, screen_w))
    y2 = max(0, min(rect.y + rect.h, screen_h))
    w, h = x2 - x1, y2 - y1
    w -= w % 2
    h -= h % 2
    if w < MIN_SIZE or h < MIN_SIZE:
        raise AreaError(f"A área de gravação é pequena demais ({w}×{h}). "
                        f"O mínimo é {MIN_SIZE}×{MIN_SIZE} pixels visíveis na tela.")
    return Rect(x1, y1, w, h)


def crop_values(rect: Rect, screen_w: int, screen_h: int) -> dict[str, int]:
    """Converte o retângulo nas margens de recorte usadas pelo ``gfxcapture``."""
    return {
        "crop_left": rect.x,
        "crop_top": rect.y,
        "crop_right": screen_w - (rect.x + rect.w),
        "crop_bottom": screen_h - (rect.y + rect.h),
    }


def resolve(cfg: FolderConfig) -> ResolvedArea:
    """Calcula a área atual a partir da configuração. Pode levantar ``AreaError``."""
    from ..win32 import winapi

    sw, sh = winapi.screen_size()
    if cfg.mode == MODE_SCREEN:
        return ResolvedArea(normalize(Rect(0, 0, sw, sh), sw, sh), f"Tela inteira ({sw}×{sh})")

    if cfg.mode == MODE_REGION:
        if not cfg.region:
            raise AreaError("Nenhum retângulo definido. Clique em “Desenhar retângulo”.")
        r = normalize(cfg.region, sw, sh)
        return ResolvedArea(r, f"Retângulo {r.w}×{r.h}")

    if cfg.mode == MODE_WINDOW:
        if not cfg.window:
            raise AreaError("Nenhuma janela escolhida. Clique em “Escolher janela”.")
        win = winapi.find_window(cfg.window.title, cfg.window.exe, cfg.window.class_name)
        if not win:
            raise WindowNotFound(f"A janela “{cfg.window.title}” ({cfg.window.exe}) não está aberta.")
        if winapi.is_minimized(win.hwnd):
            winapi.bring_to_front(win.hwnd)
        rect = winapi.window_rect(win.hwnd) or win.rect
        r = normalize(Rect(*rect), sw, sh)
        return ResolvedArea(r, f"Janela “{win.title}” {r.w}×{r.h}", hwnd=win.hwnd)

    raise AreaError(f"Modo desconhecido: {cfg.mode}")
