# -*- coding: utf-8 -*-
"""Captura leve de previa de monitor via Win32 GDI sem dependencias externas."""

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


def capture_monitor_ppm(monitor_idx=0, max_width=800, max_height=450):
    """Captura o monitor indicado, redimensiona em GDI e retorna (ppm_bytes, w, h) ou None."""
    rects = get_monitor_rects()
    idx = monitor_idx if 0 <= monitor_idx < len(rects) else 0
    sx, sy, sw, sh = rects[idx]
    if sw <= 0 or sh <= 0:
        return None

    scale = min(max_width / sw, max_height / sh, 1.0)
    tw = max(16, int(sw * scale))
    th = max(16, int(sh * scale))

    src_dc = None
    mem_dc = None
    hbmp = None
    old_obj = None
    try:
        src_dc = user32.GetDC(None)
        if not src_dc:
            return None
        mem_dc = gdi32.CreateCompatibleDC(src_dc)
        if not mem_dc:
            return None
        hbmp = gdi32.CreateCompatibleBitmap(src_dc, tw, th)
        if not hbmp:
            return None
        old_obj = gdi32.SelectObject(mem_dc, hbmp)

        gdi32.SetStretchBltMode(mem_dc, COLORONCOLOR)
        ok = gdi32.StretchBlt(
            mem_dc, 0, 0, tw, th,
            src_dc, sx, sy, sw, sh,
            SRCCOPY | CAPTUREBLT,
        )
        if not ok:
            return None

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = tw
        bmi.bmiHeader.biHeight = -th  # top-down
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB

        buf_size = tw * th * 4
        bgra = (ctypes.c_ubyte * buf_size)()
        lines = gdi32.GetDIBits(mem_dc, hbmp, 0, th, bgra, ctypes.byref(bmi), DIB_RGB_COLORS)
        if lines != th:
            return None

        raw = memoryview(bgra).tobytes()
        rgb = bytearray(tw * th * 3)
        rgb[0::3] = raw[2::4]
        rgb[1::3] = raw[1::4]
        rgb[2::3] = raw[0::4]

        header = f"P6\n{tw} {th}\n255\n".encode("ascii")
        return header + bytes(rgb), tw, th
    except Exception:
        return None
    finally:
        if mem_dc and old_obj:
            gdi32.SelectObject(mem_dc, old_obj)
        if hbmp:
            gdi32.DeleteObject(hbmp)
        if mem_dc:
            gdi32.DeleteDC(mem_dc)
        if src_dc:
            user32.ReleaseDC(None, src_dc)
