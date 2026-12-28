# -*- coding: utf-8 -*-
"""Captura leve de previa de monitor via Win32 GDI com reuso de buffers."""

import ctypes
from ctypes import wintypes

try:
    from PIL import Image
except ImportError:
    Image = None

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
BLACKNESS = 0x00000042
COLORONCOLOR = 3
HALFTONE = 4
DIB_RGB_COLORS = 0
BI_RGB = 0
SPI_GETWORKAREA = 0x0030
PW_CLIENTONLY = 0x00000001
PW_RENDERFULLCONTENT = 0x00000002

user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.ReleaseDC.restype = ctypes.c_int
user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
user32.PrintWindow.restype = wintypes.BOOL

gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.DeleteDC.restype = wintypes.BOOL
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL
gdi32.SetStretchBltMode.argtypes = [wintypes.HDC, ctypes.c_int]
gdi32.SetStretchBltMode.restype = ctypes.c_int
gdi32.PatBlt.argtypes = [
    wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.DWORD,
]
gdi32.PatBlt.restype = wintypes.BOOL
gdi32.StretchBlt.argtypes = [
    wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.DWORD,
]
gdi32.StretchBlt.restype = wintypes.BOOL
gdi32.CreateDIBSection.argtypes = [
    wintypes.HDC,
    ctypes.c_void_p,
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p),
    wintypes.HANDLE,
    wintypes.DWORD,
]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
user32.GetWindowRect.restype = wintypes.BOOL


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


def find_window_info(target_title):
    """Retorna (hwnd, left, top, width, height, is_minimized) da janela visivel com o titulo informado."""
    needle = (target_title or "").strip().lower()
    if not needle:
        return None
    found = []

    def _cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip().lower()
        if title == needle or needle in title:
            is_min = bool(user32.IsIconic(hwnd))
            rect = RECT()
            if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                w = int(rect.right - rect.left)
                h = int(rect.bottom - rect.top)
                if is_min or (w >= 64 and h >= 64):
                    found.append((int(hwnd), int(rect.left), int(rect.top), max(0, w), max(0, h), is_min))
                    return False
        return True

    cb = WNDENUMPROC(_cb)
    user32.EnumWindows(cb, 0)
    return found[0] if found else None


def find_window_rect(target_title):
    """Retorna (left, top, width, height) da janela visivel com o titulo informado, ou None."""
    info = find_window_info(target_title)
    if not info or info[5]:
        return None
    return info[1], info[2], info[3], info[4]


class ScreenPreviewCapturer:
    """Mantem DC e DIBSection reutilizaveis para captura de baixissima latencia."""

    def __init__(self):
        self._src_dc = None
        self._mem_dc = None
        self._hbmp = None
        self._old_obj = None
        self._win_dc = None
        self._win_hbmp = None
        self._win_old_obj = None
        self._win_size = (0, 0)
        self._bits_ptr = ctypes.c_void_p()
        self._tw = 0
        self._th = 0
        self._rgb = None
        self._header = b""
        self._bmi = BITMAPINFO()
        self._bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        self._bmi.bmiHeader.biPlanes = 1
        self._bmi.bmiHeader.biBitCount = 32
        self._bmi.bmiHeader.biCompression = BI_RGB
        self._cached_rects = []
        self._cached_rects_ts = 0.0
        self.last_window_minimized = False
        self.last_content_box = (0.0, 0.0, 1.0, 1.0)  # (nx, ny, nw, nh) normalizado no frame 16:9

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
        self._bmi.bmiHeader.biWidth = tw
        self._bmi.bmiHeader.biHeight = -th  # top-down: sem inversao vertical
        self._bmi.bmiHeader.biSizeImage = tw * th * 4
        bits = ctypes.c_void_p()
        self._hbmp = gdi32.CreateDIBSection(
            self._src_dc,
            ctypes.byref(self._bmi),
            DIB_RGB_COLORS,
            ctypes.byref(bits),
            None,
            0,
        )
        if not self._hbmp or not bits.value:
            self.close()
            return False
        self._bits_ptr = bits
        self._old_obj = gdi32.SelectObject(self._mem_dc, self._hbmp)
        # HALFTONE preserva nitidez de texto em reducoes e zoom (evita serrilhado)
        gdi32.SetStretchBltMode(self._mem_dc, HALFTONE)
        self._tw = tw
        self._th = th
        return True

    def _get_target_rect(self, monitor_idx, window_title):
        if window_title:
            return find_window_rect(window_title)
        import time
        now = time.perf_counter()
        if not self._cached_rects or (now - self._cached_rects_ts) > 2.0:
            self._cached_rects = get_monitor_rects()
            self._cached_rects_ts = now
        idx = monitor_idx if 0 <= monitor_idx < len(self._cached_rects) else 0
        return self._cached_rects[idx]

    def _ensure_win_buffer(self, sw, sh):
        if self._win_dc and self._win_hbmp and self._win_size == (sw, sh):
            return True
        self._close_win_buffer()
        self._win_dc = gdi32.CreateCompatibleDC(self._src_dc)
        if not self._win_dc:
            return False
        self._win_hbmp = gdi32.CreateCompatibleBitmap(self._src_dc, sw, sh)
        if not self._win_hbmp:
            self._close_win_buffer()
            return False
        self._win_old_obj = gdi32.SelectObject(self._win_dc, self._win_hbmp)
        self._win_size = (sw, sh)
        return True

    def _close_win_buffer(self):
        if self._win_dc and self._win_old_obj:
            gdi32.SelectObject(self._win_dc, self._win_old_obj)
            self._win_old_obj = None
        if self._win_hbmp:
            gdi32.DeleteObject(self._win_hbmp)
            self._win_hbmp = None
        if self._win_dc:
            gdi32.DeleteDC(self._win_dc)
            self._win_dc = None
        self._win_size = (0, 0)

    def _capture_into_dib(
        self,
        monitor_idx=0,
        max_width=960,
        max_height=540,
        window_title=None,
        source_scale=1.0,
        source_ox=0.0,
        source_oy=0.0,
    ):
        target_ratio = 16.0 / 9.0
        if max_width / max(1, max_height) > target_ratio:
            th = max(16, int(max_height))
            tw = max(16, int(th * target_ratio))
        else:
            tw = max(16, int(max_width))
            th = max(16, int(tw / target_ratio))

        if not self._ensure_buffers(tw, th):
            return None

        src_scale = max(0.2, min(3.0, float(source_scale)))

        if window_title:
            info = find_window_info(window_title)
            if not info:
                self.last_window_minimized = False
                self.last_content_box = (0.0, 0.0, 1.0, 1.0)
                gdi32.PatBlt(self._mem_dc, 0, 0, tw, th, BLACKNESS)
                return tw, th
            hwnd, sx, sy, sw, sh, is_min = info
            if is_min or sw <= 0 or sh <= 0:
                self.last_window_minimized = True
                self.last_content_box = (0.0, 0.0, 1.0, 1.0)
                gdi32.PatBlt(self._mem_dc, 0, 0, tw, th, BLACKNESS)
                return tw, th
            self.last_window_minimized = False

            gdi32.PatBlt(self._mem_dc, 0, 0, tw, th, BLACKNESS)
            fit = min(tw / sw, th / sh)
            bw = sw * fit
            bh = sh * fit
            self.last_content_box = (
                ((tw - bw) / 2.0) / tw,
                ((th - bh) / 2.0) / th,
                bw / tw,
                bh / th,
            )
            dw = max(1, int(round(bw * src_scale)))
            dh = max(1, int(round(bh * src_scale)))
            dx = int(round((tw - dw) / 2.0 + float(source_ox) * tw))
            dy = int(round((th - dh) / 2.0 + float(source_oy) * th))

            # Captura isolada diretamente da janela alvo via PrintWindow (evita bloco cinza/janelas na frente)
            captured = False
            if self._ensure_win_buffer(sw, sh):
                gdi32.PatBlt(self._win_dc, 0, 0, sw, sh, BLACKNESS)
                if user32.PrintWindow(wintypes.HWND(hwnd), self._win_dc, PW_RENDERFULLCONTENT):
                    gdi32.StretchBlt(
                        self._mem_dc, dx, dy, dw, dh,
                        self._win_dc, 0, 0, sw, sh,
                        SRCCOPY,
                    )
                    captured = True
            if not captured:
                gdi32.StretchBlt(
                    self._mem_dc, dx, dy, dw, dh,
                    self._src_dc, sx, sy, sw, sh,
                    SRCCOPY,
                )
            return tw, th

        self.last_window_minimized = False
        rect = self._get_target_rect(monitor_idx, None)
        if not rect:
            return None
        sx, sy, sw, sh = rect
        if sw <= 0 or sh <= 0:
            return None

        fit = min(tw / sw, th / sh)
        bw = sw * fit
        bh = sh * fit
        self.last_content_box = (
            ((tw - bw) / 2.0) / tw,
            ((th - bh) / 2.0) / th,
            bw / tw,
            bh / th,
        )
        dw = max(1, int(round(bw * src_scale)))
        dh = max(1, int(round(bh * src_scale)))
        dx = int(round((tw - dw) / 2.0 + float(source_ox) * tw))
        dy = int(round((th - dh) / 2.0 + float(source_oy) * th))

        if dx > 0 or dy > 0 or dw < tw or dh < th:
            gdi32.PatBlt(self._mem_dc, 0, 0, tw, th, BLACKNESS)

        ok = gdi32.StretchBlt(
            self._mem_dc, dx, dy, dw, dh,
            self._src_dc, sx, sy, sw, sh,
            SRCCOPY,
        )
        if not ok:
            return None
        return tw, th

    def capture_raw_bgra(
        self,
        monitor_idx=0,
        width=1280,
        height=720,
        window_title=None,
        source_scale=1.0,
        source_ox=0.0,
        source_oy=0.0,
    ):
        """Retorna bytes BGR0 crus (largura x altura x 4) para envio direto ao FFmpeg rawvideo."""
        dims = self._capture_into_dib(
            monitor_idx, width, height, window_title, source_scale, source_ox, source_oy
        )
        if not dims:
            return None
        tw, th = dims
        return ctypes.string_at(self._bits_ptr.value, tw * th * 4)

    def capture_pil(
        self,
        monitor_idx=0,
        max_width=960,
        max_height=540,
        window_title=None,
        source_scale=1.0,
        source_ox=0.0,
        source_oy=0.0,
    ):
        """Retorna (PIL.Image RGB, largura, altura) direto da resolucao nativa com HALFTONE."""
        if Image is None:
            return None
        dims = self._capture_into_dib(
            monitor_idx, max_width, max_height, window_title, source_scale, source_ox, source_oy
        )
        if not dims:
            return None
        tw, th = dims
        size = tw * th * 4
        raw = ctypes.string_at(self._bits_ptr.value, size)
        img = Image.frombuffer("RGB", (tw, th), raw, "raw", "BGRX", 0, 1)
        return img, tw, th

    def capture_ppm(self, monitor_idx=0, max_width=960, max_height=540, window_title=None):
        dims = self._capture_into_dib(monitor_idx, max_width, max_height, window_title)
        if not dims:
            return None
        tw, th = dims
        size = tw * th * 4
        raw = ctypes.string_at(self._bits_ptr.value, size)
        if self._rgb is None or len(self._rgb) != tw * th * 3:
            self._rgb = bytearray(tw * th * 3)
            self._header = f"P6\n{tw} {th}\n255\n".encode("ascii")
        rgb = self._rgb
        rgb[0::3] = raw[2::4]
        rgb[1::3] = raw[1::4]
        rgb[2::3] = raw[0::4]
        return self._header + bytes(rgb), tw, th

    def close(self):
        self._close_win_buffer()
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
        self._bits_ptr = ctypes.c_void_p()
        self._tw = 0
        self._th = 0
        self._rgb = None
        self._header = b""


def capture_monitor_ppm(monitor_idx=0, max_width=800, max_height=450):
    """Helper stateless para chamadas pontuais."""
    cap = ScreenPreviewCapturer()
    try:
        return cap.capture_ppm(monitor_idx, max_width, max_height)
    finally:
        cap.close()
