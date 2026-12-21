import ctypes
from ctypes import wintypes
import threading
import time

user32 = ctypes.windll.user32

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
LWA_ALPHA = 0x00000002
WDA_NONE = 0x00000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011


class OverlayWindowController:
    """Controls Win32 layered transparency and screen-capture exclusion for the overlay window."""

    def __init__(self, default_opacity: int = 85, capture_protected: bool = True) -> None:
        self._lock = threading.Lock()
        self.hwnd: int | None = None
        self.opacity: int = max(45, min(100, int(default_opacity)))
        self.capture_protected: bool = bool(capture_protected)
        self.protection_active: bool = False

    def attach_hwnd(self, hwnd: int) -> None:
        with self._lock:
            self.hwnd = int(hwnd)
            self._apply_opacity_locked()
            self._apply_capture_protection_locked()

    def attach_by_title(self, title: str, retries: int = 20, delay: float = 0.1) -> bool:
        for _ in range(retries):
            hwnd = user32.FindWindowW(None, title)
            if hwnd:
                self.attach_hwnd(hwnd)
                return True
            time.sleep(delay)
        return False

    def set_opacity(self, percent: int) -> int:
        with self._lock:
            self.opacity = max(45, min(100, int(percent)))
            self._apply_opacity_locked()
            return self.opacity

    def toggle_capture_protection(self) -> bool:
        with self._lock:
            self.capture_protected = not self.capture_protected
            self._apply_capture_protection_locked()
            return self.capture_protected

    def _apply_opacity_locked(self) -> None:
        if not self.hwnd:
            return
        alpha = max(115, min(255, round((self.opacity / 100.0) * 255)))
        ex_style = user32.GetWindowLongW(wintypes.HWND(self.hwnd), GWL_EXSTYLE)
        if not (ex_style & WS_EX_LAYERED):
            user32.SetWindowLongW(
                wintypes.HWND(self.hwnd),
                GWL_EXSTYLE,
                ex_style | WS_EX_LAYERED,
            )
        user32.SetLayeredWindowAttributes(
            wintypes.HWND(self.hwnd),
            0,
            alpha,
            LWA_ALPHA,
        )

    def _apply_capture_protection_locked(self) -> None:
        if not self.hwnd:
            self.protection_active = False
            return
        flag = WDA_EXCLUDEFROMCAPTURE if self.capture_protected else WDA_NONE
        ok = user32.SetWindowDisplayAffinity(wintypes.HWND(self.hwnd), wintypes.DWORD(flag))
        if ok:
            current = wintypes.DWORD(0)
            user32.GetWindowDisplayAffinity(wintypes.HWND(self.hwnd), ctypes.byref(current))
            self.protection_active = current.value == WDA_EXCLUDEFROMCAPTURE
        else:
            self.protection_active = False
