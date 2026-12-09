"""Chamadas diretas à API do Windows (via ctypes, sem dependências extras).

* DPI: o processo trabalha em pixels FÍSICOS. Com escala de 125 %, a tela
  1920×1080 aparece para programas "não-DPI-aware" como 1536×864; por isso
  ``enable_dpi_awareness`` deve ser chamado antes de qualquer janela existir.
* ``exclude_from_capture``: faz uma janela aparecer só para o usuário e ficar
  fora de qualquer gravação de tela (Windows 10 2004+).
* Enumeração de janelas e seus limites reais (sem a sombra invisível do Win11).
"""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

WDA_NONE = 0x0
WDA_EXCLUDEFROMCAPTURE = 0x11
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
GW_OWNER = 4
SM_CXSCREEN, SM_CYSCREEN = 0, 1
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SW_RESTORE = 9

user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindow.restype = wintypes.HWND
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

_EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    exe: str
    class_name: str
    rect: tuple[int, int, int, int]  # x, y, w, h (pixels físicos)
    minimized: bool


# ----------------------------------------------------------------------- DPI
def enable_dpi_awareness() -> None:
    """Per-Monitor-V2: coordenadas sempre em pixels físicos."""
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


def screen_size() -> tuple[int, int]:
    """Resolução física do monitor principal (ex.: 1920×1080)."""
    return user32.GetSystemMetrics(SM_CXSCREEN), user32.GetSystemMetrics(SM_CYSCREEN)


# ------------------------------------------------------ exclusão de captura
def exclude_from_capture(hwnd: int, exclude: bool = True) -> bool:
    """A janela continua visível para o usuário, mas some das gravações."""
    return bool(user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE if exclude else WDA_NONE))


# ------------------------------------------------------------- janelas
def _text(hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _exe(hwnd: int) -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not h:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value)
        return ""
    finally:
        kernel32.CloseHandle(h)


def _cloaked(hwnd: int) -> bool:
    val = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(val), ctypes.sizeof(val))
    return val.value != 0


def window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Limites visíveis da janela (sem a borda/sombra invisível do Windows 11)."""
    r = wintypes.RECT()
    hr = dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r))
    if hr != 0 and not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def is_window(hwnd: int) -> bool:
    return bool(hwnd) and bool(user32.IsWindow(hwnd))


def is_minimized(hwnd: int) -> bool:
    return bool(user32.IsIconic(hwnd))


def bring_to_front(hwnd: int) -> None:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)


def list_windows(exclude_pid: int | None = None) -> list[WindowInfo]:
    """Janelas "de aplicativo" visíveis, como as que aparecem no Alt+Tab."""
    exclude_pid = os.getpid() if exclude_pid is None else exclude_pid
    result: list[WindowInfo] = []

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd) or _cloaked(hwnd):
            return True
        if user32.GetWindow(hwnd, GW_OWNER):
            return True
        if user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
            return True
        title = _text(hwnd)
        if not title.strip():
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == exclude_pid:
            return True
        rect = window_rect(hwnd)
        if not rect or rect[2] < 50 or rect[3] < 50:
            if not user32.IsIconic(hwnd):
                return True
        result.append(WindowInfo(int(hwnd), title, _exe(hwnd), _class(hwnd),
                                 rect or (0, 0, 0, 0), bool(user32.IsIconic(hwnd))))
        return True

    user32.EnumWindows(_EnumProc(callback), 0)
    return result


def find_window(title: str, exe: str, class_name: str = "") -> WindowInfo | None:
    """Reencontra uma janela salva: título+programa, depois só programa, depois só título."""
    wins = list_windows()
    for w in wins:
        if w.title == title and w.exe.lower() == exe.lower():
            return w
    same_exe = [w for w in wins if exe and w.exe.lower() == exe.lower()
                and (not class_name or w.class_name == class_name)]
    if len(same_exe) == 1:
        return same_exe[0]
    for w in wins:
        if title and w.title == title:
            return w
    return None
