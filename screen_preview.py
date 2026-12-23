# -*- coding: utf-8 -*-
"""Captura leve de previa de monitor via Win32 GDI com reuso de buffers."""

import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
COLORONCOLOR = 3
DIB_RGB_COLORS = 0
BI_RGB = 0
SPI_GETWORKAREA = 0x0030


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wintypes.BOOL,
    wintypes.HMONITOR,
    wintypes.HDC,
    ctypes.POINTER(RECT),
    wintypes.LPARAM,
)


def get_work_area():
    """Retorna (x, y, largura, altura) da area util do Windows (sem barra de tarefas)."""
    rect = RECT()
    if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        return rect.left, rect.top, max(360, rect.right - rect.left), max(360, rect.bottom - rect.top)
    return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def get_monitor_rects():
    """Lista os retangulos (left, top, width, height) dos monitores ativos."""
    rects = []

    def _cb(_hmon, _hdc, lprect, _data):
        r = lprect.contents
        rects.append((int(r.left), int(r.top), int(r.right - r.left), int(r.bottom - r.top)))
        return True

    cb = MONITORENUMPROC(_cb)
    user32.EnumDisplayMonitors(None, None, cb, 0)
    if not rects:
        w = max(1, int(user32.GetSystemMetrics(0)))
        h = max(1, int(user32.GetSystemMetrics(1)))
        rects.append((0, 0, w, h))
    return rects


WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
DWMWA_CLOAKED = 14
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
GW_OWNER = 4


def list_open_windows(
    exclude_titles=(
        "Gravador Leve",
        "Ajustes",
        "Program Manager",
        "Microsoft Text Input Application",
        "Windows Input Experience",
    )
):
    """Lista apenas janelas realmente visiveis (ignora apps UWP cloaked/suspensos e toolwindows)."""
    titles = []
    seen = set()
    excl = {t.lower() for t in exclude_titles}
    dwmapi = getattr(ctypes.windll, "dwmapi", None)

    def _cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        if dwmapi is not None:
            cloaked = ctypes.c_int(0)
            rc = dwmapi.DwmGetWindowAttribute(
                wintypes.HWND(hwnd),
                ctypes.c_uint(DWMWA_CLOAKED),
                ctypes.byref(cloaked),
                ctypes.sizeof(cloaked),
            )
            if rc == 0 and cloaked.value != 0:
                return True
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if ex_style & WS_EX_TOOLWINDOW:
            return True
        if user32.GetWindow(hwnd, GW_OWNER):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title or title.lower() in excl:
            return True
        rect = RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return True
        w = rect.right - rect.left
        h = rect.bottom - rect.top
        if w < 120 or h < 80:
            return True
        if title not in seen:
            seen.add(title)
            titles.append(title)
        return True

    cb = WNDENUMPROC(_cb)
    user32.EnumWindows(cb, 0)
    return titles


class ScreenPreviewCapturer:
    """Mantem DC, bitmap e buffer reutilizaveis para reduzir latencia da previa."""

    def __init__(self):
        self._src_dc = None
        self._mem_dc = None
        self._hbmp = None
        self._old_obj = None
        self._tw = 0
        self._th = 0
        self._bgra = None
        self._rgb = None
        self._header = b""
        self._bmi = BITMAPINFO()
        self._bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        self._bmi.bmiHeader.biPlanes = 1
        self._bmi.bmiHeader.biBitCount = 32
        self._bmi.bmiHeader.biCompression = BI_RGB

    def _ensure_buffers(self, tw, th):
        if self._src_dc and self._mem_dc and self._hbmp and self._tw == tw and self._th == th:
            return True
        self.close()
        self._src_dc = user32.GetDC(None)
        if not self._src_dc:
            return False
        self._mem_dc = gdi32.CreateCompatibleDC(self._src_dc)
        if not self._mem_dc:
            self.close()
            return False
        self._hbmp = gdi32.CreateCompatibleBitmap(self._src_dc, tw, th)
        if not self._hbmp:
            self.close()
            return False
        self._old_obj = gdi32.SelectObject(self._mem_dc, self._hbmp)
        gdi32.SetStretchBltMode(self._mem_dc, COLORONCOLOR)
        self._bmi.bmiHeader.biWidth = tw
        self._bmi.bmiHeader.biHeight = -th
        self._bgra = (ctypes.c_ubyte * (tw * th * 4))()
        self._rgb = bytearray(tw * th * 3)
        self._header = f"P6\n{tw} {th}\n255\n".encode("ascii")
        self._tw = tw
        self._th = th
        return True

    def capture_ppm(self, monitor_idx=0, max_width=960, max_height=540):
        rects = get_monitor_rects()
        idx = monitor_idx if 0 <= monitor_idx < len(rects) else 0
        sx, sy, sw, sh = rects[idx]
        if sw <= 0 or sh <= 0:
            return None

        scale = min(max_width / sw, max_height / sh, 1.0)
        tw = max(16, int(sw * scale))
        th = max(16, int(sh * scale))

        if not self._ensure_buffers(tw, th):
            return None

        ok = gdi32.StretchBlt(
            self._mem_dc, 0, 0, tw, th,
            self._src_dc, sx, sy, sw, sh,
            SRCCOPY | CAPTUREBLT,
        )
        if not ok:
            return None

        lines = gdi32.GetDIBits(
            self._mem_dc, self._hbmp, 0, th, self._bgra, ctypes.byref(self._bmi), DIB_RGB_COLORS
        )
        if lines != th:
            return None

        raw = memoryview(self._bgra).tobytes()
        rgb = self._rgb
        rgb[0::3] = raw[2::4]
        rgb[1::3] = raw[1::4]
        rgb[2::3] = raw[0::4]
        return self._header + bytes(rgb), tw, th

    def close(self):
        if self._mem_dc and self._old_obj:
            gdi32.SelectObject(self._mem_dc, self._old_obj)
            self._old_obj = None
        if self._hbmp:
            gdi32.DeleteObject(self._hbmp)
            self._hbmp = None
        if self._mem_dc:
            gdi32.DeleteDC(self._mem_dc)
            self._mem_dc = None
        if self._src_dc:
            user32.ReleaseDC(None, self._src_dc)
            self._src_dc = None
        self._tw = 0
        self._th = 0
        self._bgra = None
        self._rgb = None
        self._header = b""


def capture_monitor_ppm(monitor_idx=0, max_width=800, max_height=450):
    """Helper stateless para chamadas pontuais."""
    cap = ScreenPreviewCapturer()
    try:
        return cap.capture_ppm(monitor_idx, max_width, max_height)
    finally:
        cap.close()
