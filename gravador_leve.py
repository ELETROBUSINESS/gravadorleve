import atexit
from collections import deque
import csv
import ctypes
from ctypes import wintypes
from datetime import datetime
import json
import math
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import wave

import pyaudiowpatch as pyaudio

try:
    from PIL import Image, ImageDraw, ImageFont, ImageTk
except ImportError:
    Image = None
    ImageDraw = None
    ImageFont = None
    ImageTk = None

from icons import render_icon, render_pill_image
from profile_avatar import (
    AVATAR_FILENAME_LG,
    AVATAR_FILENAME_SM,
    OVERLAY_POSITIONS,
    OVERLAY_SIZES,
    build_profile_avatars,
    build_profile_overlay_png,
    clear_profile_avatars,
    clear_profile_overlay,
    first_word_name,
    profile_initials,
)
from screen_preview import ScreenPreviewCapturer, get_work_area, list_open_windows
from updater import (
    UpdateError,
    download_installer,
    fetch_update_manifest,
    is_newer_version,
    launch_installer,
)
from version import APP_EXE_NAME, APP_NAME, APP_VERSION, DEFAULT_UPDATE_MANIFEST_URL

# Diretorios base (funciona tanto em .py quanto em .exe via PyInstaller)
BASE_DIR = (
    os.path.dirname(sys.executable)
    if getattr(sys, "frozen", False)
    else os.path.dirname(os.path.abspath(__file__))
)
APP_DATA_DIR = os.path.join(
    os.environ.get("APPDATA") or os.path.expanduser("~"),
    APP_EXE_NAME,
)
try:
    os.makedirs(APP_DATA_DIR, exist_ok=True)
except OSError:
    APP_DATA_DIR = BASE_DIR
DOWNLOADS_DIR = os.path.join(os.path.expanduser("~"), "Downloads")
GRAVADOR_DIR = os.path.join(DOWNLOADS_DIR, "gravador")
AUTO_EDITOR_DIR = os.path.join(DOWNLOADS_DIR, "auto-editor")
LEGACY_CONFIG_PATH = os.path.join(BASE_DIR, "gravador_config.json")
CONFIG_PATH = os.path.join(APP_DATA_DIR, "gravador_config.json")
LOG_PATH = os.path.join(APP_DATA_DIR, "gravador_erro.log")

# Diagnostico de desempenho (pode ligar/desligar em Ajustes)
DEFAULT_PERF_MONITOR = False
PERF_INTERVAL_SEC = 2.0
UPDATE_POLL_INTERVAL_MS = 300_000  # 5 minutos
SPINNER_FRAMES = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")

# Constantes Win32
GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_MINIMIZEBOX = 0x00020000
WS_SYSMENU = 0x00080000
WS_CAPTION = 0x00C00000
SW_MINIMIZE = 6
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SM_CMONITORS = 80
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
VK_P = 0x50
VK_F9 = 0x78
HOTKEY_PAUSE_ID = 1
HOTKEY_RECORD_ID = 2
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_VM_READ = 0x0010

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

user32.GetParent.argtypes = [wintypes.HWND]
user32.GetParent.restype = wintypes.HWND
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long
user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL


class FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", wintypes.DWORD),
        ("dwHighDateTime", wintypes.DWORD),
    ]


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


kernel32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MEMORYSTATUSEX)]
kernel32.GlobalMemoryStatusEx.restype = wintypes.BOOL
kernel32.GetSystemTimes.argtypes = [
    ctypes.POINTER(FILETIME),
    ctypes.POINTER(FILETIME),
    ctypes.POINTER(FILETIME),
]
kernel32.GetSystemTimes.restype = wintypes.BOOL
kernel32.GetProcessTimes.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(FILETIME),
    ctypes.POINTER(FILETIME),
    ctypes.POINTER(FILETIME),
    ctypes.POINTER(FILETIME),
]
kernel32.GetProcessTimes.restype = wintypes.BOOL
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.GetCurrentProcess.argtypes = []
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.K32GetProcessMemoryInfo.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
    wintypes.DWORD,
]
kernel32.K32GetProcessMemoryInfo.restype = wintypes.BOOL

# Presets minimalistas (chave interna -> tupla w, h, fps)
PRESETS = {
    "Leve": (1280, 720, 30),
    "Equilibrado": (1280, 720, 60),
    "Alta": (1920, 1080, 30),
}
PRESET_ALIASES = {
    "Leve (720p • 30 fps)": "Leve",
    "Equilibrado (720p • 60 fps)": "Equilibrado",
    "Nítido (1080p • 30 fps)": "Alta",
    "Alta (1080p • 30 fps)": "Alta",
}
DEFAULT_PRESET = "Equilibrado"

# Cache de probes do FFmpeg (evita disparar subprocessos a cada gravacao)
_ENCODER_CACHE = {}       # ffmpeg_bin -> {"codec": str, "label": str, "pix_fmt": str}
_AMF_CACHE = {}           # mantido para compatibilidade
_DDAGRAB_CACHE = {}       # (ffmpeg_bin, monitor_idx, fps, pix_fmt) -> (ok, (w, h) | None)
_THREAD_QUEUE_CACHE = {}  # ffmpeg_bin -> bool (aceita -thread_queue_size como opcao de entrada)

# Paleta Dark Minimalista (ELETRO)
BG = "#0B0B0D"
SURFACE = "#141418"
SURFACE_HOVER = "#1E1E24"
BORDER = "#24242A"
TEXT = "#F8FAFC"
MUTED = "#8E8E98"
ACCENT = "#E0131A"
ACCENT_HOVER = "#FF2B32"
WHITE = "#FFFFFF"
BAR_TRACK = "#1E1E24"
BADGE_BG = "#141416"
BADGE_MUTED = "#8E8E98"

DB_MIN = -60.0
DB_MAX = 0.0

PERF_CSV_HEADERS = [
    "timestamp",
    "fase",
    "elapsed_s",
    "sys_cpu_pct",
    "ram_used_mb",
    "ram_avail_mb",
    "ram_pct",
    "ff_cpu_pct",
    "ff_ram_mb",
    "app_cpu_pct",
    "app_ram_mb",
    "ff_fps",
    "ff_speed",
    "ff_drop_frames",
    "ff_dup_frames",
    "ff_bitrate",
    "mic_q",
    "sys_q",
    "mic_gaps",
    "sys_gaps",
]


def _unique_dirs(dirs):
    seen = set()
    result = []
    for d in dirs:
        if not d:
            continue
        norm = os.path.normcase(os.path.abspath(d))
        if norm not in seen:
            seen.add(norm)
            result.append(d)
    return result


def resource_path(filename):
    candidates = [BASE_DIR]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(meipass)
    for d in candidates:
        p = os.path.join(d, filename)
        if os.path.isfile(p):
            return p
    return os.path.join(BASE_DIR, filename)


def log_error(msg):
    try:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n{'-' * 40}\n")
    except Exception:
        pass


def _registry_path_dirs():
    """Le o PATH atualizado direto do Registro do Windows (ignora cache de sessao)."""
    if os.name != "nt":
        return []
    dirs = []
    try:
        import winreg
        targets = (
            (winreg.HKEY_CURRENT_USER, r"Environment"),
            (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
        )
        for root, subkey in targets:
            try:
                with winreg.OpenKey(root, subkey) as key:
                    val, _ = winreg.QueryValueEx(key, "Path")
                    if isinstance(val, str):
                        for item in val.split(";"):
                            expanded = os.path.expandvars(item.strip())
                            if expanded:
                                dirs.append(expanded)
            except OSError:
                continue
    except Exception:
        pass
    return dirs


def _common_binary_dirs(name):
    """Locais padrao onde winget/scoop/choco ou instalacoes manuais colocam binarios."""
    dirs = []
    local_app = os.environ.get("LOCALAPPDATA") or ""
    user_profile = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    prog_files = os.environ.get("ProgramFiles") or r"C:\Program Files"
    prog_data = os.environ.get("ProgramData") or r"C:\ProgramData"

    if local_app:
        dirs.append(os.path.join(local_app, "Microsoft", "WinGet", "Links"))
    dirs.extend([
        os.path.join(user_profile, "scoop", "shims"),
        os.path.join(prog_data, "chocolatey", "bin"),
        r"C:\ffmpeg\bin",
        os.path.join(prog_files, "ffmpeg", "bin"),
    ])

    low = name.lower()
    if local_app and ("ffmpeg" in low or "ffprobe" in low):
        import glob
        winget_pkgs = os.path.join(local_app, "Microsoft", "WinGet", "Packages")
        for pattern in (
            os.path.join(winget_pkgs, "*FFmpeg*", "*", "bin"),
            os.path.join(winget_pkgs, "*FFmpeg*", "bin"),
            os.path.join(winget_pkgs, "*ffmpeg*", "*", "bin"),
            os.path.join(winget_pkgs, "*ffmpeg*", "bin"),
        ):
            dirs.extend(glob.glob(pattern))
    return dirs


def find_binary(name, extra_dirs=()):
    search_dirs = _unique_dirs([BASE_DIR, GRAVADOR_DIR, *extra_dirs])
    for d in search_dirs:
        candidate = os.path.join(d, name)
        if os.path.isfile(candidate):
            return candidate
    found = shutil.which(name)
    if found:
        return found
    for d in _unique_dirs([*_registry_path_dirs(), *_common_binary_dirs(name)]):
        candidate = os.path.join(d, name)
        if os.path.isfile(candidate):
            return candidate
    return None


def check_free_disk_mb(path, min_mb=500):
    """Retorna (ok, free_mb) para o disco onde path reside."""
    try:
        probe = path
        while probe and not os.path.exists(probe):
            parent = os.path.dirname(probe)
            if parent == probe:
                break
            probe = parent
        if not probe:
            probe = os.path.expanduser("~")
        usage = shutil.disk_usage(probe)
        free_mb = usage.free / (1024 * 1024)
        return (free_mb >= min_mb), free_mb
    except Exception:
        return True, -1.0


def cleanup_stale_temp_dirs(max_age_sec=300):
    """Remove sobras de pastas gravador_leve_* antigas em %TEMP%."""
    tmp_root = tempfile.gettempdir()
    now = time.time()
    try:
        for name in os.listdir(tmp_root):
            if not name.startswith("gravador_leve_"):
                continue
            full = os.path.join(tmp_root, name)
            if not os.path.isdir(full):
                continue
            try:
                if (now - os.path.getmtime(full)) > max_age_sec:
                    shutil.rmtree(full, ignore_errors=True)
            except Exception:
                pass
    except Exception:
        pass


def get_monitor_count():
    try:
        return max(1, int(user32.GetSystemMetrics(SM_CMONITORS)))
    except Exception:
        return 1


def format_time(seconds):
    total = max(0, int(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def chunk_peak_db(raw_bytes):
    """Calcula o pico em dBFS de um buffer PCM int16 (varredura em C)."""
    n = len(raw_bytes) // 2
    if n <= 0:
        return DB_MIN
    try:
        samples = struct.unpack_from(f"<{n}h", raw_bytes)
        peak = max(abs(min(samples)), max(samples))
        if peak <= 0:
            return DB_MIN
        return max(DB_MIN, 20.0 * math.log10(peak / 32768.0))
    except Exception:
        return DB_MIN


def _ft_to_int(ft):
    return (int(ft.dwHighDateTime) << 32) | int(ft.dwLowDateTime)


class WinMetricsSampler:
    """Coleta leve de CPU e RAM do sistema, do app e do processo FFmpeg via Win32."""

    def __init__(self):
        self.cpu_count = max(1, os.cpu_count() or 1)
        self._lock = threading.Lock()
        self._prev_sys = None
        self._prev_app = None
        self._prev_ff = None  # (pid, kernel, user, ts)
        self.total_ram_mb = 0.0
        self._refresh_total_ram()
        self._seed()

    def _refresh_total_ram(self):
        try:
            mem = MEMORYSTATUSEX()
            mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                self.total_ram_mb = mem.ullTotalPhys / (1024 * 1024)
        except Exception:
            pass

    def _read_sys_times(self):
        idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
        if kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return (_ft_to_int(idle), _ft_to_int(kernel), _ft_to_int(user))
        return None

    def _read_proc_times_and_mem(self, handle):
        c_t, e_t, k_t, u_t = FILETIME(), FILETIME(), FILETIME(), FILETIME()
        times = None
        if kernel32.GetProcessTimes(
            handle, ctypes.byref(c_t), ctypes.byref(e_t), ctypes.byref(k_t), ctypes.byref(u_t)
        ):
            times = (_ft_to_int(k_t), _ft_to_int(u_t))

        mem_mb = None
        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        if kernel32.K32GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
            mem_mb = pmc.WorkingSetSize / (1024 * 1024)
        return times, mem_mb

    def _seed(self):
        now = time.perf_counter()
        self._prev_sys = self._read_sys_times()
        app_t, _ = self._read_proc_times_and_mem(kernel32.GetCurrentProcess())
        if app_t:
            self._prev_app = (app_t[0], app_t[1], now)

    def reset_ffmpeg(self):
        with self._lock:
            self._prev_ff = None

    def sample(self, ff_pid=None):
        with self._lock:
            now = time.perf_counter()
            out = {
                "sys_cpu_pct": None,
                "ram_used_mb": None,
                "ram_avail_mb": None,
                "ram_pct": None,
                "ff_cpu_pct": None,
                "ff_ram_mb": None,
                "app_cpu_pct": None,
                "app_ram_mb": None,
            }

            # Memoria global do sistema
            try:
                mem = MEMORYSTATUSEX()
                mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
                if kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                    self.total_ram_mb = mem.ullTotalPhys / (1024 * 1024)
                    out["ram_pct"] = float(mem.dwMemoryLoad)
                    out["ram_avail_mb"] = mem.ullAvailPhys / (1024 * 1024)
                    out["ram_used_mb"] = (mem.ullTotalPhys - mem.ullAvailPhys) / (1024 * 1024)
            except Exception:
                pass

            # CPU global do sistema
            try:
                cur_sys = self._read_sys_times()
                if cur_sys and self._prev_sys:
                    d_idle = cur_sys[0] - self._prev_sys[0]
                    d_total = (cur_sys[1] - self._prev_sys[1]) + (cur_sys[2] - self._prev_sys[2])
                    if d_total > 0:
                        cpu = (1.0 - (d_idle / d_total)) * 100.0
                        out["sys_cpu_pct"] = max(0.0, min(100.0, cpu))
                if cur_sys:
                    self._prev_sys = cur_sys
            except Exception:
                pass

            # Proprio processo (Gravador Leve)
            try:
                app_t, app_mem = self._read_proc_times_and_mem(kernel32.GetCurrentProcess())
                out["app_ram_mb"] = app_mem
                if app_t and self._prev_app:
                    dt = now - self._prev_app[2]
                    if dt > 0.05:
                        proc_sec = ((app_t[0] - self._prev_app[0]) + (app_t[1] - self._prev_app[1])) / 10_000_000.0
                        cpu = (proc_sec / (dt * self.cpu_count)) * 100.0
                        out["app_cpu_pct"] = max(0.0, min(100.0, cpu))
                if app_t:
                    self._prev_app = (app_t[0], app_t[1], now)
            except Exception:
                pass

            # Processo filho FFmpeg
            if ff_pid:
                handle = None
                try:
                    handle = kernel32.OpenProcess(
                        PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, False, int(ff_pid)
                    )
                    if not handle:
                        handle = kernel32.OpenProcess(
                            PROCESS_QUERY_LIMITED_INFORMATION, False, int(ff_pid)
                        )
                    if handle:
                        ff_t, ff_mem = self._read_proc_times_and_mem(handle)
                        out["ff_ram_mb"] = ff_mem
                        if ff_t:
                            if self._prev_ff and self._prev_ff[0] == ff_pid:
                                dt = now - self._prev_ff[3]
                                if dt > 0.05:
                                    proc_sec = ((ff_t[0] - self._prev_ff[1]) + (ff_t[1] - self._prev_ff[2])) / 10_000_000.0
                                    cpu = (proc_sec / (dt * self.cpu_count)) * 100.0
                                    out["ff_cpu_pct"] = max(0.0, min(100.0, cpu))
                            self._prev_ff = (ff_pid, ff_t[0], ff_t[1], now)
                except Exception:
                    pass
                finally:
                    if handle:
                        try:
                            kernel32.CloseHandle(handle)
                        except Exception:
                            pass
            else:
                self._prev_ff = None

            return out


def _fmt_opt(val, decimals=1):
    if val is None:
        return ""
    if isinstance(val, int):
        return str(val)
    return f"{val:.{decimals}f}"


def _avg(values):
    return (sum(values) / len(values)) if values else None


class PerfMonitor:
    """Grava amostras periodicas leves em CSV durante a sessao e gera resumo."""

    def __init__(self, sampler, session, output_dir, stamp, baseline_rows, meta):
        self.sampler = sampler
        self.session = session
        self.output_dir = output_dir
        self.meta = dict(meta)
        os.makedirs(self.output_dir, exist_ok=True)
        self.csv_path = os.path.join(self.output_dir, f"perf_{stamp}.csv")
        self.baseline_rows = list(baseline_rows or [])
        self._stop_event = threading.Event()
        self._thread = None
        self._fh = None
        self._writer = None
        self._lock = threading.Lock()
        self._records = []
        self._last_live_text = ""
        self._last_ff_pid = None

    @property
    def last_live_text(self):
        return self._last_live_text

    def start(self):
        try:
            self._fh = open(self.csv_path, "w", newline="", encoding="utf-8")
            self._writer = csv.writer(self._fh)
            self._writer.writerow(PERF_CSV_HEADERS)
            for row in self.baseline_rows:
                self._writer.writerow([
                    row.get("timestamp", ""),
                    "antes",
                    "0.0",
                    _fmt_opt(row.get("sys_cpu_pct")),
                    _fmt_opt(row.get("ram_used_mb"), 0),
                    _fmt_opt(row.get("ram_avail_mb"), 0),
                    _fmt_opt(row.get("ram_pct"), 0),
                    "", "",
                    _fmt_opt(row.get("app_cpu_pct")),
                    _fmt_opt(row.get("app_ram_mb"), 1),
                    "", "", "", "", "",
                    "", "", "", "",
                ])
            self._fh.flush()
        except Exception:
            self._close_file()
            return

        self.sampler.reset_ffmpeg()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        tick_count = 0
        while not self._stop_event.wait(PERF_INTERVAL_SEC):
            snap = self.session.perf_snapshot()
            ff_pid = snap.get("ff_pid")
            if ff_pid != self._last_ff_pid:
                self._last_ff_pid = ff_pid
                self.sampler.reset_ffmpeg()
            metrics = self.sampler.sample(ff_pid=ff_pid)
            if not snap.get("recording"):
                fase = "finalizando"
            elif snap.get("paused"):
                fase = "pausado"
            else:
                fase = "gravando"
            ts = datetime.now().strftime("%H:%M:%S")

            rec = {
                "timestamp": ts,
                "fase": fase,
                "elapsed_s": snap.get("elapsed", 0.0),
                **metrics,
                "ff_fps": snap.get("fps"),
                "ff_speed": snap.get("speed"),
                "ff_drop_frames": snap.get("drop_frames"),
                "ff_dup_frames": snap.get("dup_frames"),
                "ff_bitrate": snap.get("bitrate", ""),
                "mic_q": snap.get("mic_q"),
                "sys_q": snap.get("sys_q"),
                "mic_gaps": snap.get("mic_gaps"),
                "sys_gaps": snap.get("sys_gaps"),
            }
            with self._lock:
                self._records.append(rec)
                if self._writer:
                    try:
                        self._writer.writerow([
                            rec["timestamp"],
                            rec["fase"],
                            _fmt_opt(rec["elapsed_s"]),
                            _fmt_opt(rec["sys_cpu_pct"]),
                            _fmt_opt(rec["ram_used_mb"], 0),
                            _fmt_opt(rec["ram_avail_mb"], 0),
                            _fmt_opt(rec["ram_pct"], 0),
                            _fmt_opt(rec["ff_cpu_pct"]),
                            _fmt_opt(rec["ff_ram_mb"], 1),
                            _fmt_opt(rec["app_cpu_pct"]),
                            _fmt_opt(rec["app_ram_mb"], 1),
                            _fmt_opt(rec["ff_fps"], 1),
                            _fmt_opt(rec["ff_speed"], 3),
                            _fmt_opt(rec["ff_drop_frames"]),
                            _fmt_opt(rec["ff_dup_frames"]),
                            rec["ff_bitrate"],
                            _fmt_opt(rec["mic_q"]),
                            _fmt_opt(rec["sys_q"]),
                            _fmt_opt(rec["mic_gaps"]),
                            _fmt_opt(rec["sys_gaps"]),
                        ])
                        tick_count += 1
                        if tick_count % 3 == 0:
                            self._fh.flush()
                    except Exception:
                        pass

            parts = []
            if metrics["sys_cpu_pct"] is not None:
                parts.append(f"CPU {metrics['sys_cpu_pct']:.0f}%")
            if metrics["ram_pct"] is not None:
                parts.append(f"RAM {metrics['ram_pct']:.0f}%")
            if snap.get("fps") is not None and not snap.get("paused"):
                parts.append(f"{snap['fps']:.1f} fps")
            if snap.get("drop_frames") is not None and not snap.get("paused"):
                parts.append(f"drop {snap['drop_frames']}")
            self._last_live_text = " • ".join(parts)

    def _close_file(self):
        if self._fh:
            try:
                self._fh.flush()
                self._fh.close()
            except Exception:
                pass
            self._fh = None
            self._writer = None

    def stop(self, final_video_path=None, totals=None, delete_file=False):
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=3)
            self._thread = None
        self._close_file()

        if delete_file:
            try:
                if os.path.isfile(self.csv_path):
                    os.remove(self.csv_path)
            except Exception:
                pass
            return None

        if final_video_path and os.path.isfile(self.csv_path):
            base, _ = os.path.splitext(final_video_path)
            target_csv = f"{base}_perf.csv"
            try:
                os.replace(self.csv_path, target_csv)
                self.csv_path = target_csv
            except Exception:
                pass

        return self._build_summary(totals or {})

    def _build_summary(self, totals):
        with self._lock:
            recs = [r for r in self._records if r["fase"] == "gravando"]

        b_cpu = [r["sys_cpu_pct"] for r in self.baseline_rows if r.get("sys_cpu_pct") is not None]
        b_ram = [r["ram_pct"] for r in self.baseline_rows if r.get("ram_pct") is not None]

        sys_cpu = [r["sys_cpu_pct"] for r in recs if r["sys_cpu_pct"] is not None]
        ram_pct = [r["ram_pct"] for r in recs if r["ram_pct"] is not None]
        ram_avail = [r["ram_avail_mb"] for r in recs if r["ram_avail_mb"] is not None]
        ff_cpu = [r["ff_cpu_pct"] for r in recs if r["ff_cpu_pct"] is not None]
        ff_ram = [r["ff_ram_mb"] for r in recs if r["ff_ram_mb"] is not None]
        app_cpu = [r["app_cpu_pct"] for r in recs if r["app_cpu_pct"] is not None]
        app_ram = [r["app_ram_mb"] for r in recs if r["app_ram_mb"] is not None]
        fps_vals = [
            r["ff_fps"] for r in recs
            if r["ff_fps"] is not None and r["ff_fps"] > 0.5 and r["elapsed_s"] >= 2.0
        ]
        speed_vals = [
            r["ff_speed"] for r in recs
            if r["ff_speed"] is not None and r["ff_speed"] > 0.0 and r["elapsed_s"] >= 2.0
        ]

        drops = int(totals.get("drops", 0))
        dups = int(totals.get("dups", 0))
        mic_gaps = int(totals.get("mic_gaps", 0))
        sys_gaps = int(totals.get("sys_gaps", 0))
        warnings = int(totals.get("warnings", 0))
        dur = float(totals.get("duration_s", 0.0))

        # Linha compacta para tela Salvo
        def _p(val, unit="%", dec=0):
            return f"{val:.{dec}f}{unit}" if val is not None else "N/D"

        line1 = (
            f"PC: CPU {_p(_avg(sys_cpu))} (máx {_p(max(sys_cpu) if sys_cpu else None)})"
            f" • RAM {_p(_avg(ram_pct))} (livre mín {_p(min(ram_avail) if ram_avail else None, ' MB')})"
        )
        line2 = (
            f"FF: {_p(_avg(fps_vals), ' fps', 1)}"
            f" • CPU {_p(_avg(ff_cpu), '%', 1)}"
            f" • drop {drops} • gaps {mic_gaps}/{sys_gaps}"
        )

        # Texto completo para copiar e colar
        report_lines = [
            f"=== Diagnóstico Gravador Leve ({self.meta.get('preset', '?')}) ===",
            f"Config: {self.meta.get('w')}x{self.meta.get('h')} @ {self.meta.get('fps')} fps"
            f" | Nativo: {self.meta.get('native_res', 'N/D')}"
            f" | {self.meta.get('encoder')} ({self.meta.get('pix_fmt')}) + {self.meta.get('capture')}",
            f"Duração: {dur:.1f}s | Amostras gravando: {len(recs)} | CPU lógicas: {self.sampler.cpu_count}"
            f" | RAM total: {self.sampler.total_ram_mb:.0f} MB",
            f"Áudio: ganho +{self.meta.get('mic_gain_db', 0):.0f} dB | melhorar voz: {self.meta.get('mic_enhance')}"
            f" | buffer mic/PC: {self.meta.get('mic_buf', '?')}/{self.meta.get('sys_buf', '?')}",
            f"Antes (baseline {len(self.baseline_rows)} amostras): CPU méd {_p(_avg(b_cpu))} | RAM méd {_p(_avg(b_ram))}",
            f"Sistema gravando: CPU méd {_p(_avg(sys_cpu))} / máx {_p(max(sys_cpu) if sys_cpu else None)}"
            f" | RAM méd {_p(_avg(ram_pct))} / máx {_p(max(ram_pct) if ram_pct else None)}"
            f" | RAM livre mín {_p(min(ram_avail) if ram_avail else None, ' MB')}",
            f"FFmpeg: CPU méd {_p(_avg(ff_cpu), '%', 1)} / máx {_p(max(ff_cpu) if ff_cpu else None, '%', 1)}"
            f" | RAM méd {_p(_avg(ff_ram), ' MB', 1)} / máx {_p(max(ff_ram) if ff_ram else None, ' MB', 1)}",
            f"App Python: CPU méd {_p(_avg(app_cpu), '%', 1)} | RAM méd {_p(_avg(app_ram), ' MB', 1)}",
            f"Vídeo FFmpeg: FPS méd {_p(_avg(fps_vals), '', 1)} / mín {_p(min(fps_vals) if fps_vals else None, '', 1)}"
            f" | speed méd {_p(_avg(speed_vals), 'x', 3)}"
            f" | drop_frames: {drops} | dup_frames: {dups} ({(dups / max(1.0, dur * float(self.meta.get('fps') or 1))) * 100:.1f}%) | avisos stderr: {warnings}",
            f"Áudio gaps (>80 ms): mic={mic_gaps} | pc={sys_gaps}",
            f"CSV: {os.path.basename(self.csv_path)}",
        ]

        return {
            "csv_path": self.csv_path,
            "line1": line1,
            "line2": line2,
            "report_text": "\n".join(report_lines),
        }


def probe_hardware_encoder(ffmpeg_bin):
    """Detecta o melhor encoder de hardware disponivel (AMF, NVENC, QSV) com fallback para x264."""
    if ffmpeg_bin in _ENCODER_CACHE:
        return _ENCODER_CACHE[ffmpeg_bin]

    candidates = (
        ("h264_nvenc", "NVENC", ("nv12", "yuv420p"), ["-preset", "p2", "-rc", "vbr", "-cq", "24", "-b:v", "0"]),
        ("h264_amf", "AMD AMF", ("nv12", "yuv420p"), ["-rc", "cqp", "-qp_i", "24", "-qp_p", "26", "-quality", "speed"]),
        ("h264_qsv", "Intel QSV", ("nv12", "yuv420p"), ["-preset", "veryfast", "-global_quality", "24"]),
    )

    for codec, label, pix_fmts, extra_args in candidates:
        for pix_fmt in pix_fmts:
            try:
                proc = subprocess.run(
                    [
                        ffmpeg_bin, "-hide_banner", "-loglevel", "error",
                        "-f", "lavfi", "-i", "color=black:s=640x360:d=0.1",
                        "-frames:v", "1",
                        "-c:v", codec, *extra_args,
                        "-pix_fmt", pix_fmt,
                        "-f", "null", "-",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                if proc.returncode == 0:
                    res = {"codec": codec, "label": label, "pix_fmt": pix_fmt}
                    _ENCODER_CACHE[ffmpeg_bin] = res
                    if codec == "h264_amf":
                        _AMF_CACHE[ffmpeg_bin] = {"ok": True, "pix_fmt": pix_fmt}
                    return res
            except Exception:
                pass

    res = {"codec": "libx264", "label": "x264", "pix_fmt": "yuv420p"}
    _ENCODER_CACHE[ffmpeg_bin] = res
    _AMF_CACHE[ffmpeg_bin] = {"ok": False, "pix_fmt": "yuv420p"}
    return res


def probe_amf(ffmpeg_bin):
    """Testa h264_amf com nv12 (nativo AMD) e faz fallback para yuv420p; cacheado."""
    if ffmpeg_bin in _AMF_CACHE:
        return _AMF_CACHE[ffmpeg_bin]

    for pix_fmt in ("nv12", "yuv420p"):
        try:
            proc = subprocess.run(
                [
                    ffmpeg_bin, "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=black:s=640x360:d=0.1",
                    "-frames:v", "1",
                    "-c:v", "h264_amf", "-rc", "cqp", "-qp_i", "24", "-qp_p", "26",
                    "-quality", "speed", "-pix_fmt", pix_fmt,
                    "-f", "null", "-",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if proc.returncode == 0:
                res = {"ok": True, "pix_fmt": pix_fmt}
                _AMF_CACHE[ffmpeg_bin] = res
                return res
        except Exception:
            pass

    res = {"ok": False, "pix_fmt": "yuv420p"}
    _AMF_CACHE[ffmpeg_bin] = res
    return res


def probe_input_thread_queue_size(ffmpeg_bin):
    """Detecta se o FFmpeg aceita -thread_queue_size como opcao de entrada (removido no 9.1+)."""
    if ffmpeg_bin in _THREAD_QUEUE_CACHE:
        return _THREAD_QUEUE_CACHE[ffmpeg_bin]
    ok = False
    try:
        res = subprocess.run(
            [
                ffmpeg_bin, "-hide_banner", "-loglevel", "error",
                "-thread_queue_size", "64",
                "-f", "lavfi", "-i", "color=c=black:s=64x64:r=1",
                "-frames:v", "1", "-f", "null", "-",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        ok = res.returncode == 0
    except Exception:
        ok = False
    _THREAD_QUEUE_CACHE[ffmpeg_bin] = ok
    return ok


def probe_ddagrab(ffmpeg_bin, monitor_idx, fps, pix_fmt):
    """Testa ddagrab e extrai a resolucao nativa do monitor (imune a escala de DPI)."""
    key = (ffmpeg_bin, int(monitor_idx), int(fps), pix_fmt)
    if key in _DDAGRAB_CACHE:
        return _DDAGRAB_CACHE[key]

    try:
        proc = subprocess.run(
            [
                ffmpeg_bin, "-hide_banner", "-loglevel", "info",
                "-f", "lavfi",
                "-i", f"ddagrab=output_idx={monitor_idx}:framerate={fps}:draw_mouse=1",
                "-vf", f"hwdownload,format=bgra,format={pix_fmt}",
                "-frames:v", "1",
                "-f", "null", "-",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if proc.returncode != 0:
            _DDAGRAB_CACHE[key] = (False, None)
            return False, None
        stderr_text = proc.stderr.decode("utf-8", errors="ignore")
        input_part = stderr_text.split("Output #0")[0]
        m = re.search(r"Video:.*?\b(\d{3,5})x(\d{3,5})\b", input_part)
        native_res = None
        if m:
            nw, nh = int(m.group(1)), int(m.group(2))
            if 320 <= nw <= 7680 and 240 <= nh <= 4320:
                native_res = (nw, nh)
        _DDAGRAB_CACHE[key] = (True, native_res)
        return True, native_res
    except Exception:
        _DDAGRAB_CACHE[key] = (False, None)
        return False, None


def get_wasapi_devices(pa):
    """Localiza automaticamente o loopback da saida padrao e o microfone padrao."""
    mic = None
    loopback = None

    try:
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        in_idx = wasapi.get("defaultInputDevice", -1)
        if in_idx is not None and in_idx >= 0:
            mic = pa.get_device_info_by_index(in_idx)
    except Exception:
        try:
            mic = pa.get_default_input_device_info()
        except Exception:
            mic = None

    try:
        if hasattr(pa, "get_default_wasapi_loopback"):
            loopback = pa.get_default_wasapi_loopback()
        else:
            wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
            speakers = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
            if speakers.get("isLoopbackDevice"):
                loopback = speakers
            else:
                for dev in pa.get_loopback_device_info_generator():
                    if speakers["name"] in dev["name"]:
                        loopback = dev
                        break
    except Exception:
        loopback = None

    return mic, loopback


class AudioLevelMonitor:
    """Monitora niveis de pico em dBFS de um dispositivo sem gravar em disco."""

    def __init__(self, pa, device_info):
        self.pa = pa
        self.device_info = device_info
        self.stream = None
        self.level_db = DB_MIN

    def _callback(self, in_data, frame_count, time_info, status):
        self.level_db = chunk_peak_db(in_data)
        return (None, pyaudio.paContinue)

    def start(self):
        if not self.device_info:
            return False
        rate = int(self.device_info["defaultSampleRate"])
        channels = max(1, int(self.device_info["maxInputChannels"]))
        for buf_frames in (2048, 1024):
            try:
                self.stream = self.pa.open(
                    format=pyaudio.paInt16,
                    channels=channels,
                    rate=rate,
                    input=True,
                    input_device_index=int(self.device_info["index"]),
                    frames_per_buffer=buf_frames,
                    stream_callback=self._callback,
                    start=False,
                )
                self.stream.start_stream()
                return True
            except Exception:
                if self.stream:
                    try:
                        self.stream.close()
                    except Exception:
                        pass
                    self.stream = None
        self.stop()
        return False

    def stop(self):
        if self.stream:
            try:
                if self.stream.is_active():
                    self.stream.stop_stream()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        self.level_db = DB_MIN


class WavCapture:
    """Captura audio em WAV com preenchimento de silencio e buffer pre-alocado."""

    def __init__(self, pa, device_info, out_path):
        self.pa = pa
        self.device_info = device_info
        self.out_path = out_path
        self.rate = int(device_info["defaultSampleRate"])
        self.channels = max(1, int(device_info["maxInputChannels"]))
        self.bytes_per_frame = self.channels * 2  # int16
        self._chunk_frames = 4096
        self._zero_chunk = b"\x00" * (self.bytes_per_frame * self._chunk_frames)
        self.q = queue.Queue(maxsize=400)
        self.dropped_chunks = 0
        self.stop_event = threading.Event()
        self.t0 = 0.0
        self.t_end = 0.0
        self.frames_written = 0
        self.silence_events = 0
        self.silence_frames = 0
        self.frames_per_buffer = 0
        self.stream = None
        self.wf = None
        self.thread = None
        self.last_error = None

    def _callback(self, in_data, frame_count, time_info, status):
        try:
            self.q.put_nowait((time.perf_counter(), in_data, frame_count))
        except queue.Full:
            self.dropped_chunks += 1
        return (None, pyaudio.paContinue)

    def _write_silence(self, frames):
        chunk = self._chunk_frames
        while frames > 0:
            n = min(frames, chunk)
            if n == chunk:
                self.wf.writeframesraw(self._zero_chunk)
            else:
                self.wf.writeframesraw(self._zero_chunk[: n * self.bytes_per_frame])
            self.frames_written += n
            frames -= n

    def _writer_loop(self):
        gap_threshold = int(self.rate * 0.08)  # 80 ms
        while not self.stop_event.is_set() or not self.q.empty():
            try:
                now, data, nframes = self.q.get(timeout=0.05)
            except queue.Empty:
                continue
            chunk_start = (now - self.t0) - (nframes / self.rate)
            expected = max(0, int(chunk_start * self.rate))
            gap = expected - self.frames_written
            if gap > gap_threshold:
                self.silence_events += 1
                self.silence_frames += gap
                self._write_silence(gap)
            self.wf.writeframesraw(data)
            self.frames_written += nframes

        tail = int((self.t_end - self.t0) * self.rate) - self.frames_written
        if tail > gap_threshold:
            self._write_silence(tail)

    def start(self):
        self.wf = wave.open(self.out_path, "wb")
        self.wf.setnchannels(self.channels)
        self.wf.setsampwidth(2)
        self.wf.setframerate(self.rate)
        self.t0 = time.perf_counter()
        self.t_end = self.t0
        self.thread = threading.Thread(target=self._writer_loop, daemon=True)
        self.thread.start()

        for buf_frames in (2048, 1024):
            try:
                self.stream = self.pa.open(
                    format=pyaudio.paInt16,
                    channels=self.channels,
                    rate=self.rate,
                    input=True,
                    input_device_index=int(self.device_info["index"]),
                    frames_per_buffer=buf_frames,
                    stream_callback=self._callback,
                    start=False,
                )
                self.stream.start_stream()
                self.frames_per_buffer = buf_frames
                self.last_error = None
                return True
            except Exception as exc:
                self.last_error = str(exc)
                if self.stream:
                    try:
                        self.stream.close()
                    except Exception:
                        pass
                    self.stream = None

        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=2)
        if self.wf:
            self.wf.close()
            self.wf = None
        if os.path.exists(self.out_path):
            os.remove(self.out_path)
        return False

    def stop(self):
        self.t_end = time.perf_counter()
        if self.stream:
            try:
                if self.stream.is_active():
                    self.stream.stop_stream()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=5)
        if self.wf:
            self.wf.close()
            self.wf = None
        return os.path.isfile(self.out_path) and os.path.getsize(self.out_path) > 44


class RecordingSession:
    """Gerencia segmentos de gravacao (com otimizacao GPU/RAM e monitor opcional)."""

    def __init__(
        self,
        ffmpeg_bin,
        monitor_idx,
        preset_name,
        preset_tuple,
        output_dir,
        mic_gain_db=5.0,
        mic_enhance=True,
        perf_sampler=None,
        baseline_rows=None,
        profile_overlay_path=None,
        profile_pos="Inferior esquerdo",
        window_title=None,
        capture_mic=True,
        capture_sys=True,
        source_scale=1.0,
        source_ox=0.0,
        source_oy=0.0,
    ):
        self.ffmpeg_bin = ffmpeg_bin
        self.monitor_idx = monitor_idx
        self.window_title = (window_title or "").strip() or None
        self.preset_name = preset_name
        self.w, self.h, self.fps = preset_tuple
        self.output_dir = output_dir
        self.mic_gain_db = float(mic_gain_db)
        self.mic_enhance = bool(mic_enhance)
        self.capture_mic = bool(capture_mic)
        self.capture_sys = bool(capture_sys)
        self.source_scale = float(source_scale)
        self.source_ox = float(source_ox)
        self.source_oy = float(source_oy)
        self._feeder_stop = None
        self._feeder_thread = None
        self.perf_sampler = perf_sampler
        self.baseline_rows = baseline_rows or []
        self.profile_overlay_path = profile_overlay_path if (profile_overlay_path and os.path.isfile(profile_overlay_path)) else None
        self.profile_pos = profile_pos if profile_pos in OVERLAY_POSITIONS else "Inferior esquerdo"
        self.tmp_dir = tempfile.mkdtemp(prefix="gravador_leve_")

        self.pa = None
        self.mic_dev = None
        self.sys_dev = None
        self.use_amf = False
        self.video_codec = "libx264"
        self.encoder_label = "x264"
        self.pix_fmt = "yuv420p"
        self.use_ddagrab = False
        self.native_res = None

        self.segments = []
        self.active_proc = None
        self.active_stderr = []
        self.active_progress = {}
        self.active_mic = None
        self.active_sys = None
        self.active_paths = None
        self.seg_start_ts = 0.0
        self.elapsed_before = 0.0
        self.is_recording = False
        self.is_paused = False
        self.lock = threading.Lock()

        # Contadores acumulados para o resumo de desempenho
        self.total_drops = 0
        self.total_dups = 0
        self.total_mic_gaps = 0
        self.total_sys_gaps = 0
        self.total_warnings = 0
        self.mic_buf_used = None
        self.sys_buf_used = None
        self.perf_monitor = None
        self.perf_summary = None

    def prepare(self):
        # Folga para o Windows/driver USB liberar o microfone apos fechar o preview
        time.sleep(0.35)
        self.pa = pyaudio.PyAudio()
        self.mic_dev, self.sys_dev = get_wasapi_devices(self.pa)

        enc_info = probe_hardware_encoder(self.ffmpeg_bin)
        self.video_codec = enc_info["codec"]
        self.encoder_label = enc_info["label"]
        self.use_amf = self.video_codec == "h264_amf"
        self.pix_fmt = enc_info["pix_fmt"]

        if self.window_title:
            self.use_ddagrab = False
            self.native_res = None
            capture_label = "Janela"
        else:
            dda_ok, native_res = probe_ddagrab(self.ffmpeg_bin, self.monitor_idx, self.fps, self.pix_fmt)
            if not dda_ok and self.video_codec != "libx264" and self.pix_fmt == "nv12":
                # Fallback caso este build nao converta ddagrab para nv12
                dda_ok, native_res = probe_ddagrab(self.ffmpeg_bin, self.monitor_idx, self.fps, "yuv420p")
                if dda_ok:
                    self.pix_fmt = "yuv420p"
            self.use_ddagrab = dda_ok
            self.native_res = native_res
            capture_label = "DXGI" if self.use_ddagrab else "GDI"
        return f"{self.encoder_label} • {capture_label}"

    def _start_perf_monitor(self):
        if not self.perf_sampler or self.perf_monitor:
            return
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        native_str = f"{self.native_res[0]}x{self.native_res[1]}" if self.native_res else "N/D"
        meta = {
            "preset": self.preset_name,
            "w": self.w,
            "h": self.h,
            "fps": self.fps,
            "native_res": native_str,
            "encoder": self.encoder_label,
            "pix_fmt": self.pix_fmt,
            "capture": "DXGI" if self.use_ddagrab else "GDI",
            "mic_gain_db": self.mic_gain_db,
            "mic_enhance": self.mic_enhance,
            "mic_buf": self.mic_buf_used,
            "sys_buf": self.sys_buf_used,
        }
        self.perf_monitor = PerfMonitor(
            self.perf_sampler, self, self.output_dir, stamp, self.baseline_rows, meta
        )
        self.perf_monitor.start()

    def live_perf_text(self):
        return self.perf_monitor.last_live_text if self.perf_monitor else ""

    def perf_snapshot(self):
        with self.lock:
            ff_alive = bool(self.active_proc and self.active_proc.poll() is None)
            ff_pid = self.active_proc.pid if ff_alive else None
            prog = dict(self.active_progress) if (ff_alive and not self.is_paused) else {}
            elapsed = self.elapsed_before
            if self.is_recording and not self.is_paused and ff_alive:
                elapsed += time.perf_counter() - self.seg_start_ts
            return {
                "recording": self.is_recording,
                "ff_pid": ff_pid,
                "paused": self.is_paused,
                "elapsed": elapsed,
                "fps": prog.get("fps"),
                "speed": prog.get("speed"),
                "drop_frames": self.total_drops + int(prog.get("drop_frames") or 0),
                "dup_frames": self.total_dups + int(prog.get("dup_frames") or 0),
                "bitrate": prog.get("bitrate", ""),
                "mic_q": self.active_mic.q.qsize() if (self.active_mic and not self.is_paused) else 0,
                "sys_q": self.active_sys.q.qsize() if (self.active_sys and not self.is_paused) else 0,
                "mic_gaps": self.total_mic_gaps + (self.active_mic.silence_events if self.active_mic else 0),
                "sys_gaps": self.total_sys_gaps + (self.active_sys.silence_events if self.active_sys else 0),
            }

    def _mic_filter_chain(self):
        filters = ["aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo"]
        if self.mic_enhance:
            filters.extend([
                "highpass=f=100",
                "afftdn=nr=18:nf=-35:tn=1",
                "agate=threshold=-35dB:ratio=3:attack=10:release=180:range=0.08",
            ])
        if abs(self.mic_gain_db) >= 0.1:
            filters.append(f"volume={self.mic_gain_db:.1f}dB")
        if self.mic_enhance:
            filters.extend([
                "acompressor=threshold=-20dB:ratio=4:attack=3:release=80:makeup=1.5",
                "alimiter=limit=0.84:attack=2:release=50",
            ])
        else:
            filters.append("alimiter=limit=0.84:attack=2:release=50")
        return ",".join(filters)

    def _drain_stderr(self, pipe, buf):
        try:
            for line in iter(pipe.readline, b""):
                text = line.decode("utf-8", errors="ignore").strip()
                if text:
                    buf.append(text)
                    self.total_warnings += 1
                    if len(buf) > 30:
                        buf.pop(0)
        except Exception:
            pass
        finally:
            try:
                pipe.close()
            except Exception:
                pass

    def _drain_progress(self, pipe, stats):
        try:
            for raw in iter(pipe.readline, b""):
                line = raw.decode("utf-8", errors="ignore").strip()
                if "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k == "fps":
                    try:
                        stats["fps"] = float(v)
                    except ValueError:
                        pass
                elif k == "drop_frames":
                    try:
                        stats["drop_frames"] = int(v)
                    except ValueError:
                        pass
                elif k == "dup_frames":
                    try:
                        stats["dup_frames"] = int(v)
                    except ValueError:
                        pass
                elif k == "speed":
                    try:
                        stats["speed"] = float(v.rstrip("x").strip())
                    except ValueError:
                        pass
                elif k == "bitrate":
                    stats["bitrate"] = v.strip()
        except Exception:
            pass
        finally:
            try:
                pipe.close()
            except Exception:
                pass

    def _build_video_cmd(self, video_path):
        # Pula scale/pad quando a resolucao nativa do monitor ja bate com o preset
        if self.native_res and self.native_res == (self.w, self.h):
            scale_pad = f"format={self.pix_fmt}"
        else:
            scale_pad = (
                f"scale={self.w}:{self.h}:force_original_aspect_ratio=decrease:flags=fast_bilinear,"
                f"pad={self.w}:{self.h}:(ow-iw)/2:(oh-ih)/2,format={self.pix_fmt}"
            )

        queue_args = ["-thread_queue_size", "1024"] if probe_input_thread_queue_size(self.ffmpeg_bin) else []
        if self.window_title:
            # Usa PrintWindow via pipe rawvideo (evita bloco cinza do gdigrab em Electron/Chrome)
            video_in = [
                *queue_args,
                "-f", "rawvideo",
                "-pix_fmt", "bgr0",
                "-s", f"{self.w}x{self.h}",
                "-r", str(self.fps),
                "-i", "pipe:0",
            ]
            pre_vf = f"format={self.pix_fmt}"
        elif self.use_ddagrab:
            video_in = [
                *queue_args,
                "-f", "lavfi",
                "-i", f"ddagrab=output_idx={self.monitor_idx}:framerate={self.fps}:draw_mouse=1",
            ]
            pre_vf = f"hwdownload,format=bgra,{scale_pad}"
        else:
            video_in = [
                *queue_args,
                "-f", "gdigrab",
                "-framerate", str(self.fps),
                "-draw_mouse", "1",
                "-i", "desktop",
            ]
            pre_vf = scale_pad

        if self.profile_overlay_path and os.path.isfile(self.profile_overlay_path):
            margin = 24
            pos_map = {
                "Superior esquerdo": f"{margin}:{margin}",
                "Superior direito": f"W-w-{margin}:{margin}",
                "Inferior esquerdo": f"{margin}:H-h-{margin}",
                "Inferior direito": f"W-w-{margin}:H-h-{margin}",
            }
            xy = pos_map.get(self.profile_pos, f"{margin}:H-h-{margin}")
            if self.window_title:
                base_chain = "null"
            elif self.native_res and self.native_res == (self.w, self.h):
                base_chain = "hwdownload,format=bgra" if self.use_ddagrab else "null"
            else:
                base_scale = (
                    f"scale={self.w}:{self.h}:force_original_aspect_ratio=decrease:flags=fast_bilinear,"
                    f"pad={self.w}:{self.h}:(ow-iw)/2:(oh-ih)/2"
                )
                base_chain = f"hwdownload,format=bgra,{base_scale}" if self.use_ddagrab else base_scale
            fc = f"[0:v]{base_chain}[bg];[bg][1:v]overlay={xy}:format=auto,format={self.pix_fmt}[out]"
            input_args = [
                *video_in,
                "-i", self.profile_overlay_path,
                "-filter_complex", fc,
                "-map", "[out]",
            ]
        else:
            input_args = [
                *video_in,
                "-vf", pre_vf,
            ]

        gop = str(max(30, int(self.fps) * 2))
        is_30fps = int(self.fps) <= 30

        if self.video_codec == "h264_nvenc":
            enc_args = [
                "-c:v", "h264_nvenc",
                "-preset", "p4" if is_30fps else "p2",
                "-rc", "vbr",
                "-cq", "23" if is_30fps else "24",
                "-b:v", "0",
                "-g", gop,
                "-pix_fmt", self.pix_fmt,
            ]
        elif self.video_codec == "h264_amf":
            enc_args = [
                "-c:v", "h264_amf",
                "-rc", "cqp",
                "-qp_i", "22" if is_30fps else "24",
                "-qp_p", "24" if is_30fps else "26",
                "-quality", "balanced" if is_30fps else "speed",
                "-g", gop,
                "-pix_fmt", self.pix_fmt,
            ]
        elif self.video_codec == "h264_qsv":
            enc_args = [
                "-c:v", "h264_qsv",
                "-preset", "veryfast",
                "-global_quality", "23" if is_30fps else "24",
                "-g", gop,
                "-pix_fmt", self.pix_fmt,
            ]
        else:
            enc_args = [
                "-c:v", "libx264",
                "-preset", "veryfast" if is_30fps else "superfast",
                "-crf", "23" if is_30fps else "24",
                "-g", gop,
                "-pix_fmt", "yuv420p",
            ]

        return [
            self.ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "warning",
            "-filter_threads", "2",
            "-progress", "pipe:1", "-nostats",
            *input_args,
            "-fps_mode", "cfr",
            "-r", str(self.fps),
            *enc_args,
            "-an", "-f", "matroska",
            video_path,
        ]

    def _stop_proc_quiet(self, proc):
        if not proc:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def _refresh_pyaudio(self):
        with self.lock:
            old_pa = self.pa
            self.pa = None
        if old_pa:
            try:
                old_pa.terminate()
            except Exception:
                pass
        time.sleep(0.25)
        new_pa = pyaudio.PyAudio()
        mic_dev, sys_dev = get_wasapi_devices(new_pa)
        with self.lock:
            self.pa = new_pa
            self.mic_dev = mic_dev
            self.sys_dev = sys_dev

    def start_segment(self):
        with self.lock:
            idx = len(self.segments)
            is_resuming = idx > 0 or self.elapsed_before > 0

        if is_resuming:
            time.sleep(0.45)

        last_err = None
        for attempt in range(2):
            with self.lock:
                pa = self.pa
                mic_dev = self.mic_dev
                sys_dev = self.sys_dev

            if not pa:
                self._refresh_pyaudio()
                with self.lock:
                    pa = self.pa
                    mic_dev = self.mic_dev
                    sys_dev = self.sys_dev

            video_path = os.path.join(self.tmp_dir, f"seg_{idx:03d}_video.mkv")
            mic_path = os.path.join(self.tmp_dir, f"seg_{idx:03d}_mic.wav")
            sys_path = os.path.join(self.tmp_dir, f"seg_{idx:03d}_sys.wav")

            seg_stderr = []
            seg_progress = {}
            cmd = self._build_video_cmd(video_path)
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            stderr_thread = threading.Thread(
                target=self._drain_stderr,
                args=(proc.stderr, seg_stderr),
                daemon=True,
            )
            stderr_thread.start()
            threading.Thread(
                target=self._drain_progress,
                args=(proc.stdout, seg_progress),
                daemon=True,
            ).start()

            time.sleep(0.45)
            if proc.poll() is not None:
                stderr_thread.join(timeout=1)
                detail = "\n".join(seg_stderr[-6:]) or "FFmpeg encerrou ao iniciar."
                last_err = f"Falha ao iniciar captura de vídeo:\n{detail}"
                if attempt == 0:
                    time.sleep(0.6)
                    continue
                break

            mic_cap = None
            sys_cap = None
            audio_errors = []
            if mic_dev and self.capture_mic:
                cap = WavCapture(pa, mic_dev, mic_path)
                if cap.start():
                    mic_cap = cap
                    self.mic_buf_used = cap.frames_per_buffer
                elif cap.last_error:
                    audio_errors.append(f"Microfone: {cap.last_error}")

            if sys_dev and self.capture_sys:
                cap = WavCapture(pa, sys_dev, sys_path)
                if cap.start():
                    sys_cap = cap
                    self.sys_buf_used = cap.frames_per_buffer
                elif cap.last_error:
                    audio_errors.append(f"Som do PC: {cap.last_error}")

            if audio_errors and not mic_cap and not sys_cap:
                self._stop_proc_quiet(proc)
                last_err = "Falha ao abrir áudio:\n" + "\n".join(audio_errors)
                if attempt == 0:
                    self._refresh_pyaudio()
                    time.sleep(0.4)
                    continue
                break

            if proc.poll() is not None:
                if mic_cap:
                    mic_cap.stop()
                if sys_cap:
                    sys_cap.stop()
                stderr_thread.join(timeout=1)
                detail = "\n".join(seg_stderr[-6:]) or "FFmpeg encerrou após abrir o áudio."
                last_err = f"Falha ao manter captura de vídeo:\n{detail}"
                if attempt == 0:
                    time.sleep(0.6)
                    continue
                break

            self._start_window_feeder(proc)

            with self.lock:
                self.active_proc = proc
                self.active_stderr = seg_stderr
                self.active_progress = seg_progress
                self.active_mic = mic_cap
                self.active_sys = sys_cap
                self.active_paths = {"video": video_path, "mic": mic_path, "sys": sys_path}
                self.seg_start_ts = time.perf_counter()
                self.is_recording = True
                self.is_paused = False

            self._start_perf_monitor()
            return

        with self.lock:
            self.active_proc = None
            self.active_progress = {}
            if is_resuming:
                self.is_paused = True
        final_err = last_err or "Erro desconhecido ao iniciar/retomar gravação."
        log_error(final_err)
        raise RuntimeError(final_err)

    def _start_window_feeder(self, proc):
        if not self.window_title or not proc or not proc.stdin:
            return
        stop_ev = threading.Event()
        self._feeder_stop = stop_ev
        pipe = proc.stdin
        win_title = self.window_title
        w, h, fps = self.w, self.h, max(1, int(self.fps))
        scale = self.source_scale
        ox, oy = self.source_ox, self.source_oy

        def _loop():
            cap = ScreenPreviewCapturer()
            frame_dt = 1.0 / fps
            black_frame = b"\x00" * (w * h * 4)
            shared_lock = threading.Lock()
            shared = {"frame": black_frame}
            cap_stop = threading.Event()

            # Captura desacoplada da escrita no pipe: mesmo que PrintWindow oscile < fps,
            # o writer repete o ultimo frame e mantem o video 1:1 com o tempo real e o audio.
            def _capture_loop():
                try:
                    while not cap_stop.is_set() and not stop_ev.is_set() and proc.poll() is None:
                        t_cap = time.perf_counter()
                        raw = cap.capture_raw_bgra(
                            0, w, h, window_title=win_title,
                            source_scale=scale, source_ox=ox, source_oy=oy,
                        )
                        if raw and len(raw) == len(black_frame):
                            with shared_lock:
                                shared["frame"] = raw
                        # Evita consumir 100% CPU se a captura estiver muito rapida
                        elapsed_cap = time.perf_counter() - t_cap
                        wait_s = frame_dt - elapsed_cap
                        if wait_s > 0.002:
                            time.sleep(wait_s)
                finally:
                    cap.close()

            cap_thread = threading.Thread(target=_capture_loop, daemon=True)
            cap_thread.start()

            t0 = time.perf_counter()
            frames_sent = 0
            try:
                while not stop_ev.is_set() and proc.poll() is None:
                    now = time.perf_counter()
                    expected = int((now - t0) * fps) + 1
                    if frames_sent >= expected:
                        time.sleep(min(0.005, max(0.001, (frames_sent * frame_dt) - (now - t0))))
                        continue
                    with shared_lock:
                        frame = shared["frame"]
                    # Envia o frame atual para cada tick devido (limita rajada a 3 por vez)
                    to_send = min(3, expected - frames_sent)
                    try:
                        for _ in range(to_send):
                            pipe.write(frame)
                            frames_sent += 1
                    except (BrokenPipeError, OSError, ValueError):
                        break
            finally:
                cap_stop.set()
                cap_thread.join(timeout=2)
                try:
                    pipe.flush()
                    pipe.close()
                except Exception:
                    pass

        t = threading.Thread(target=_loop, daemon=True)
        self._feeder_thread = t
        t.start()

    def stop_segment(self):
        with self.lock:
            if not self.active_proc:
                return
            seg_dur = max(0.0, time.perf_counter() - self.seg_start_ts)
            self.elapsed_before += seg_dur
            mic_cap = self.active_mic
            sys_cap = self.active_sys
            proc = self.active_proc
            prog = self.active_progress
            paths = self.active_paths
            feeder_stop = self._feeder_stop
            feeder_thread = self._feeder_thread
            self._feeder_stop = None
            self._feeder_thread = None
            self.active_mic = None
            self.active_sys = None
            self.active_proc = None
            self.active_paths = None
            self.active_progress = {}
            self.is_paused = True

        mic_ok = mic_cap.stop() if mic_cap else False
        sys_ok = sys_cap.stop() if sys_cap else False

        try:
            if feeder_stop:
                feeder_stop.set()
            if feeder_thread:
                feeder_thread.join(timeout=3)
            elif proc.poll() is None and proc.stdin:
                proc.stdin.write(b"q\n")
                proc.stdin.flush()
                proc.stdin.close()
            proc.wait(timeout=12)
        except Exception:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

        with self.lock:
            if mic_cap:
                self.total_mic_gaps += mic_cap.silence_events
            if sys_cap:
                self.total_sys_gaps += sys_cap.silence_events
            self.total_drops += int(prog.get("drop_frames") or 0)
            self.total_dups += int(prog.get("dup_frames") or 0)
            if paths and os.path.isfile(paths["video"]) and os.path.getsize(paths["video"]) > 0:
                self.segments.append({
                    "video": paths["video"],
                    "mic": paths["mic"] if mic_ok else None,
                    "sys": paths["sys"] if sys_ok else None,
                    "dur": seg_dur,
                })

    def current_elapsed(self):
        with self.lock:
            if self.is_recording and not self.is_paused and self.active_proc:
                return self.elapsed_before + (time.perf_counter() - self.seg_start_ts)
            return self.elapsed_before

    def _mux_segment(self, seg, out_path, want_mic, want_sys):
        has_mic = bool(seg["mic"])
        has_sys = bool(seg["sys"])
        dur = max(0.2, seg["dur"])

        if not want_mic and not want_sys:
            shutil.copy2(seg["video"], out_path)
            return

        inputs = ["-i", seg["video"]]
        if want_mic:
            if has_mic:
                inputs += ["-i", seg["mic"]]
            else:
                inputs += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        if want_sys:
            if has_sys:
                inputs += ["-i", seg["sys"]]
            else:
                inputs += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]

        mic_af = self._mic_filter_chain()

        if want_mic and want_sys:
            fc = (
                f"[1:a]{mic_af},asplit=2[mic_m][mic_i];"
                "[2:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,asplit=2[sys_raw][sys_i];"
                "[sys_raw]volume=0.35[sys_m];"
                "[mic_m][sys_m]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.84:attack=2:release=50[mix]"
            )
            cmd = [
                self.ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                *inputs,
                "-filter_complex", fc,
                "-map", "0:v", "-map", "[mix]", "-map", "[mic_i]", "-map", "[sys_i]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                "-metadata:s:a:0", "title=Jogo + Microfone",
                "-metadata:s:a:1", "title=Microfone",
                "-metadata:s:a:2", "title=Som do PC",
                "-disposition:a:0", "default",
                out_path,
            ]
        else:
            title = "Microfone" if want_mic else "Som do PC"
            af = mic_af if want_mic else "aresample=48000,aformat=channel_layouts=stereo"
            cmd = [
                self.ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                *inputs,
                "-map", "0:v", "-map", "1:a",
                "-af", af,
                "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                "-metadata:s:a:0", f"title={title}",
                "-disposition:a:0", "default",
                out_path,
            ]

        res = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if res.returncode != 0:
            if os.path.isfile(out_path):
                try:
                    os.remove(out_path)
                except OSError:
                    pass
            err = res.stderr.decode("utf-8", errors="ignore").strip()
            low = err.lower()
            if "no space left" in low or "not enough space" in low or "espaco insuficiente" in low:
                raise RuntimeError("Espaço insuficiente em disco para finalizar o vídeo.")
            raise RuntimeError(f"Falha ao unir áudio e vídeo: {err[-400:]}")

    def finalize(self):
        with self.lock:
            need_stop = (not self.is_paused) and (self.active_proc is not None)
        if need_stop:
            self.stop_segment()

        with self.lock:
            pa = self.pa
            self.pa = None
            segments = list(self.segments)
            stderr_tail = "\n".join(self.active_stderr[-6:])
            self.is_recording = False
            self.is_paused = False
            totals = {
                "drops": self.total_drops,
                "dups": self.total_dups,
                "mic_gaps": self.total_mic_gaps,
                "sys_gaps": self.total_sys_gaps,
                "warnings": self.total_warnings,
                "duration_s": self.elapsed_before,
            }

        if pa:
            try:
                pa.terminate()
            except Exception:
                pass

        if not segments:
            if self.perf_monitor:
                self.perf_monitor.stop(delete_file=True)
                self.perf_monitor = None
            self.cleanup()
            msg = "Nenhum vídeo válido foi gravado."
            if stderr_tail:
                msg += f"\n\n{stderr_tail}"
            raise RuntimeError(msg)

        os.makedirs(self.output_dir, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        final_path = os.path.join(self.output_dir, f"gameplay_{stamp}.mkv")

        if self.perf_monitor:
            # Finaliza coleta antes do mux/concat para nao poluir as amostras
            self.perf_monitor.meta["mic_buf"] = self.mic_buf_used
            self.perf_monitor.meta["sys_buf"] = self.sys_buf_used
            self.perf_summary = self.perf_monitor.stop(
                final_video_path=final_path, totals=totals
            )
            self.perf_monitor = None

        want_mic = any(s["mic"] for s in segments)
        want_sys = any(s["sys"] for s in segments)

        try:
            if len(segments) == 1:
                self._mux_segment(segments[0], final_path, want_mic, want_sys)
            else:
                muxed = []
                for i, seg in enumerate(segments):
                    part_out = os.path.join(self.tmp_dir, f"mux_{i:03d}.mkv")
                    self._mux_segment(seg, part_out, want_mic, want_sys)
                    muxed.append(part_out)

                list_path = os.path.join(self.tmp_dir, "concat.txt")
                with open(list_path, "w", encoding="utf-8") as f:
                    for p in muxed:
                        name = os.path.basename(p).replace("'", "'\\''")
                        f.write(f"file '{name}'\n")

                res = subprocess.run(
                    [
                        self.ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                        "-f", "concat", "-safe", "0", "-i", list_path,
                        "-c", "copy", final_path,
                    ],
                    cwd=self.tmp_dir,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                if res.returncode != 0:
                    if os.path.isfile(final_path):
                        try:
                            os.remove(final_path)
                        except OSError:
                            pass
                    err = res.stderr.decode("utf-8", errors="ignore").strip()
                    low = err.lower()
                    if "no space left" in low or "not enough space" in low or "espaco insuficiente" in low:
                        raise RuntimeError("Espaço insuficiente em disco para juntar os segmentos.")
                    raise RuntimeError(f"Falha ao concatenar segmentos: {err[-400:]}")
        finally:
            self.cleanup()
        return final_path, self.perf_summary

    def abort(self):
        if self.perf_monitor:
            try:
                self.perf_monitor.stop(delete_file=True)
            except Exception:
                pass
            self.perf_monitor = None

        with self.lock:
            if self._feeder_stop:
                self._feeder_stop.set()
                self._feeder_stop = None
            self._feeder_thread = None
            if self.active_mic:
                try:
                    self.active_mic.stop()
                except Exception:
                    pass
                self.active_mic = None
            if self.active_sys:
                try:
                    self.active_sys.stop()
                except Exception:
                    pass
                self.active_sys = None
            if self.active_proc:
                proc = self.active_proc
                self.active_proc = None
                try:
                    if proc.poll() is None:
                        proc.terminate()
                        proc.wait(timeout=3)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            if self.pa:
                try:
                    self.pa.terminate()
                except Exception:
                    pass
                self.pa = None
            self.is_recording = False
            self.is_paused = False
        self.cleanup()

    def cleanup(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)


class PauseBadge(tk.Toplevel):
    """Badge opaca flutuante minimalista (apenas indicador + contador de tempo)."""

    def __init__(self, master, on_toggle_pause=None, position="Superior direito"):
        super().__init__(master)
        self.on_toggle_pause = on_toggle_pause
        self._drag_x = 0
        self._drag_y = 0
        self._last_sec = -1
        self._last_paused = None

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 1.0)
        self.configure(bg=BORDER)

        inner = tk.Frame(self, bg=BADGE_BG, padx=10, pady=6)
        inner.pack(padx=1, pady=1)

        self.dot_canvas = tk.Canvas(
            inner, width=10, height=10, bg=BADGE_BG, highlightthickness=0
        )
        self.dot_id = self.dot_canvas.create_oval(1, 1, 9, 9, fill=ACCENT, outline="")
        self.dot_canvas.pack(side="left", padx=(0, 7))

        self.timer_label = tk.Label(
            inner, text="00:00", bg=BADGE_BG, fg=WHITE, font=("Consolas", 10, "bold")
        )
        self.timer_label.pack(side="left")

        for w in (inner, self.dot_canvas, self.timer_label):
            w.bind("<Button-1>", self._start_drag)
            w.bind("<B1-Motion>", self._do_drag)

        self.update_idletasks()
        wx, wy, ww, wh = get_work_area()
        bw = self.winfo_reqwidth()
        bh = self.winfo_reqheight()
        margin = 20
        coords = {
            "Superior esquerdo": (wx + margin, wy + margin),
            "Superior direito": (wx + ww - bw - margin, wy + margin),
            "Inferior esquerdo": (wx + margin, wy + wh - bh - margin),
            "Inferior direito": (wx + ww - bw - margin, wy + wh - bh - margin),
        }
        px, py = coords.get(position, coords["Superior direito"])
        self.geometry(f"+{px}+{py}")

        try:
            hwnd = user32.GetParent(self.winfo_id()) or self.winfo_id()
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
            user32.SetWindowPos(
                hwnd, 0, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            )
        except Exception:
            pass

    def set_status(self, _text):
        self._last_paused = None

    def _start_drag(self, event):
        self._drag_x = event.x_root - self.winfo_x()
        self._drag_y = event.y_root - self.winfo_y()

    def _do_drag(self, event):
        x = event.x_root - self._drag_x
        y = event.y_root - self._drag_y
        self.geometry(f"+{x}+{y}")

    def update_state(self, elapsed, paused):
        sec = int(max(0, elapsed))
        if sec != self._last_sec:
            self._last_sec = sec
            self.timer_label.configure(text=format_time(sec))
        if paused != self._last_paused:
            self._last_paused = paused
            self.dot_canvas.itemconfig(self.dot_id, fill=BADGE_MUTED if paused else ACCENT)


def apply_dark_titlebar(window):
    """Ativa barra de titulo escura nativa do Windows 10/11 via DWM."""
    if os.name != "nt":
        return
    try:
        window.update_idletasks()
        hwnd = user32.GetParent(window.winfo_id()) or window.winfo_id()
        val = ctypes.c_int(1)
        for attr in (20, 19):
            res = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(hwnd),
                ctypes.c_uint(attr),
                ctypes.byref(val),
                ctypes.sizeof(val),
            )
            if res == 0:
                break
    except Exception:
        pass


class VerticalBar(tk.Canvas):
    """Barra vertical minimalista de audio (atualizada com coords/itemconfig)."""

    def __init__(self, master, width=6, height=160):
        super().__init__(master, width=width, height=height, bg=BG, highlightthickness=0)
        self.bar_w = width
        self.bar_h = height
        self.current_db = DB_MIN
        self.paused = False
        self._track_id = self.create_rectangle(0, 0, width, height, fill=BAR_TRACK, outline="")
        self._fill_id = self.create_rectangle(0, height, width, height, fill=WHITE, outline="")
        self.bind("<Configure>", self._on_configure)

    def _on_configure(self, event):
        if event.height > 1:
            self.bar_h = event.height
            self.coords(self._track_id, 0, 0, self.bar_w, self.bar_h)
            self._redraw()

    def set_paused(self, paused=True):
        self.paused = paused
        if paused:
            self.current_db = DB_MIN
        self._redraw()

    def set_db(self, db):
        self.paused = False
        if db > self.current_db:
            self.current_db = db
        else:
            self.current_db = max(DB_MIN, self.current_db - 2.4)
        self._redraw()

    def _redraw(self):
        w, h = self.bar_w, self.bar_h
        if self.paused or self.current_db <= DB_MIN + 0.5:
            self.coords(self._fill_id, 0, h, w, h)
            return
        ratio = (max(DB_MIN, min(DB_MAX, self.current_db)) - DB_MIN) / (DB_MAX - DB_MIN)
        fill_h = int(ratio * h)
        color = ACCENT if self.current_db >= -3.0 else WHITE
        self.coords(self._fill_id, 0, h - fill_h, w, h)
        self.itemconfig(self._fill_id, fill=color)


class MinimalBar(tk.Canvas):
    """Barra minimalista atualizada com coords()/itemconfig() (sem recriar itens)."""

    def __init__(self, master, height=4):
        super().__init__(master, height=height, bg=BG, highlightthickness=0)
        self.bar_h = height
        self.current_db = DB_MIN
        self.paused = False
        self.bar_w = 220
        self._track_id = self.create_rectangle(0, 0, self.bar_w, height, fill=BAR_TRACK, outline="")
        self._fill_id = self.create_rectangle(0, 0, 0, height, fill=WHITE, outline="")
        self.bind("<Configure>", self._on_configure)

    def _on_configure(self, event):
        if event.width > 1:
            self.bar_w = event.width
            self.coords(self._track_id, 0, 0, self.bar_w, self.bar_h)
            self._redraw()

    def set_paused(self, paused=True):
        self.paused = paused
        if paused:
            self.current_db = DB_MIN
        self._redraw()

    def set_db(self, db):
        self.paused = False
        if db > self.current_db:
            self.current_db = db
        else:
            self.current_db = max(DB_MIN, self.current_db - 2.4)
        self._redraw()

    def _redraw(self):
        h = self.bar_h
        if self.paused or self.current_db <= DB_MIN + 0.5:
            self.coords(self._fill_id, 0, 0, 0, h)
            return
        ratio = (max(DB_MIN, min(DB_MAX, self.current_db)) - DB_MIN) / (DB_MAX - DB_MIN)
        fill_w = int(ratio * self.bar_w)
        color = ACCENT if self.current_db >= -3.0 else WHITE
        self.coords(self._fill_id, 0, 0, fill_w, h)
        self.itemconfig(self._fill_id, fill=color)


class DarkDropdown(tk.Frame):
    """Dropdown customizado 100% dark (sem azul/branco nativo do Windows)."""

    def __init__(self, master, variable, values, on_change=None, values_provider=None, bg=None):
        surface = bg or SURFACE
        super().__init__(
            master, bg=surface, highlightbackground=BORDER, highlightthickness=1, cursor="hand2",
        )
        self.variable = variable
        self.values = list(values or [])
        self.on_change = on_change
        self.values_provider = values_provider
        self._popup = None

        self.label = tk.Label(
            self, text=self._display_text(variable.get()), bg=surface, fg=TEXT,
            font=("Segoe UI", 9), anchor="w", padx=8, pady=5, cursor="hand2",
        )
        self.label.pack(side="left", fill="x", expand=True)

        self.arrow = tk.Label(
            self, text="▾", bg=surface, fg=MUTED,
            font=("Segoe UI", 9), padx=8, cursor="hand2",
        )
        self.arrow.pack(side="right")

        for w in (self, self.label, self.arrow):
            w.bind("<Button-1>", self._toggle)
            w.bind("<Enter>", lambda e: self.configure(highlightbackground="#3A3A44"))
            w.bind("<Leave>", lambda e: self.configure(highlightbackground=BORDER))

        variable.trace_add("write", lambda *_: self._sync_label())

    def _display_text(self, val):
        s = str(val or "")
        return s if len(s) <= 34 else (s[:33] + "…")

    def _sync_label(self):
        try:
            if self.label.winfo_exists():
                self.label.configure(text=self._display_text(self.variable.get()))
        except tk.TclError:
            pass

    def _close_popup(self):
        if self._popup:
            try:
                self._popup.destroy()
            except Exception:
                pass
            self._popup = None

    def _select(self, val):
        self.variable.set(val)
        self._close_popup()
        if self.on_change:
            self.on_change(val)

    def _toggle(self, _event=None):
        if self._popup and self._popup.winfo_exists():
            self._close_popup()
            return
        if self.values_provider:
            self.values = list(self.values_provider())
        if not self.values:
            return

        self.update_idletasks()
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height() + 2
        w = max(self.winfo_width(), 160)

        popup = tk.Toplevel(self)
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)
        popup.configure(bg=BORDER)
        self._popup = popup

        inner = tk.Frame(popup, bg=SURFACE)
        inner.pack(padx=1, pady=1, fill="both", expand=True)

        current = self.variable.get()
        for val in self.values[:14]:
            is_sel = (val == current)
            item_bg = SURFACE_HOVER if is_sel else SURFACE
            lbl = tk.Label(
                inner, text=self._display_text(val), bg=item_bg,
                fg=WHITE if is_sel else TEXT,
                font=("Segoe UI", 9, "bold" if is_sel else "normal"),
                anchor="w", padx=10, pady=6, cursor="hand2",
            )
            lbl.pack(fill="x")
            lbl.bind("<Enter>", lambda e, l=lbl: l.configure(bg="#26262F"))
            lbl.bind("<Leave>", lambda e, l=lbl, b=item_bg: l.configure(bg=b))
            lbl.bind("<Button-1>", lambda e, v=val: self._select(v))

        popup.update_idletasks()
        ph = popup.winfo_reqheight()
        sh = popup.winfo_screenheight()
        if y + ph > sh - 12:
            y = max(8, self.winfo_rooty() - ph - 2)
        popup.geometry(f"{w}x{ph}+{x}+{y}")
        popup.focus_set()
        popup.bind("<FocusOut>", lambda e: self.after(120, self._close_popup))
        popup.bind("<Escape>", lambda e: self._close_popup())


class DarkSlider(tk.Canvas):
    """Slider minimalista 100% dark (substitui ttk.Scale branco/azul)."""

    def __init__(self, master, variable, from_=0.0, to=24.0, on_change=None, height=22):
        super().__init__(master, height=height, bg=BG, highlightthickness=0, cursor="hand2")
        self.variable = variable
        self.from_ = float(from_)
        self.to = float(to)
        self.on_change = on_change
        self._w = 240
        self._h = height
        self._pad = 8
        cy = height // 2
        self._track_id = self.create_line(self._pad, cy, self._w - self._pad, cy, fill=BAR_TRACK, width=4, capstyle="round")
        self._fill_id = self.create_line(self._pad, cy, self._pad, cy, fill=WHITE, width=4, capstyle="round")
        self._knob_id = self.create_oval(self._pad - 6, cy - 6, self._pad + 6, cy + 6, fill=WHITE, outline="")
        self.bind("<Configure>", self._on_configure)
        self.bind("<Button-1>", self._set_from_event)
        self.bind("<B1-Motion>", self._set_from_event)

    def _on_configure(self, event):
        if event.width > 20:
            self._w = event.width
            self._redraw()

    def _set_from_event(self, event):
        usable = max(1, self._w - 2 * self._pad)
        ratio = max(0.0, min(1.0, (event.x - self._pad) / usable))
        val = round(self.from_ + ratio * (self.to - self.from_))
        self.variable.set(val)
        self._redraw()
        if self.on_change:
            self.on_change(val)

    def _redraw(self):
        cy = self._h // 2
        usable = max(1, self._w - 2 * self._pad)
        val = max(self.from_, min(self.to, float(self.variable.get())))
        ratio = (val - self.from_) / max(0.001, (self.to - self.from_))
        kx = self._pad + int(ratio * usable)
        self.coords(self._track_id, self._pad, cy, self._w - self._pad, cy)
        self.coords(self._fill_id, self._pad, cy, kx, cy)
        self.coords(self._knob_id, kx - 6, cy - 6, kx + 6, cy + 6)


class ToggleSwitch(tk.Canvas):
    """Switch pill minimalista branco/escuro."""

    def __init__(self, master, variable, command=None):
        super().__init__(master, width=44, height=24, bg=BG, highlightthickness=0, cursor="hand2")
        self.variable = variable
        self.command = command
        self.bind("<Button-1>", self._toggle)
        self.redraw()

    def _toggle(self, _event=None):
        self.variable.set(not self.variable.get())
        self.redraw()
        if self.command:
            self.command()

    def redraw(self):
        self.delete("all")
        on = bool(self.variable.get())
        track_color = WHITE if on else SURFACE_HOVER
        knob_color = BG if on else MUTED
        self.create_oval(1, 1, 23, 23, fill=track_color, outline="")
        self.create_oval(21, 1, 43, 23, fill=track_color, outline="")
        self.create_rectangle(12, 1, 32, 23, fill=track_color, outline="")
        kx = 22 if on else 4
        self.create_oval(kx, 4, kx + 16, 20, fill=knob_color, outline="")


class QualityTooltip:
    """Popup discreto explicando resolucao e fps ao passar o mouse ou clicar no '?'."""

    def __init__(self, widget):
        self.widget = widget
        self.tip = None
        self._pinned = False
        widget.bind("<Enter>", self._on_enter)
        widget.bind("<Leave>", self._on_leave)
        widget.bind("<Button-1>", self._on_click)

    def _on_enter(self, _event=None):
        self.show()

    def _on_leave(self, _event=None):
        if not self._pinned:
            self.hide()

    def _on_click(self, _event=None):
        if self.tip and self._pinned:
            self._pinned = False
            self.hide()
        else:
            self._pinned = True
            self.show()

    def show(self):
        if self.tip:
            return
        x = self.widget.winfo_rootx() - 10
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tip = tk.Toplevel(self.widget)
        self.tip.overrideredirect(True)
        self.tip.attributes("-topmost", True)
        self.tip.configure(bg=BORDER)

        inner = tk.Frame(self.tip, bg=SURFACE, padx=12, pady=10)
        inner.pack(padx=1, pady=1)

        tk.Label(
            inner, text="Qualidade de vídeo", bg=SURFACE, fg=TEXT,
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w", pady=(0, 6))

        rows = [
            ("Leve", "1280×720  •  30 fps"),
            ("Equilibrado", "1280×720  •  60 fps"),
            ("Alta", "1920×1080  •  30 fps"),
        ]
        for name, spec in rows:
            row = tk.Frame(inner, bg=SURFACE)
            row.pack(fill="x", pady=1)
            tk.Label(
                row, text=f"{name}:", bg=SURFACE, fg=TEXT,
                font=("Segoe UI", 8, "bold"), width=11, anchor="w",
            ).pack(side="left")
            tk.Label(
                row, text=spec, bg=SURFACE, fg=MUTED,
                font=("Consolas", 8),
            ).pack(side="left")

        self.tip.geometry(f"+{x}+{y}")

    def hide(self):
        self._pinned = False
        if self.tip:
            try:
                self.tip.destroy()
            except Exception:
                pass
            self.tip = None


class GravadorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Gravador Leve")
        self.root.configure(bg=BG)
        wx, wy, ww, wh = get_work_area()
        init_w = min(1040, max(540, ww - 80))
        init_h = min(740, max(560, wh - 60))
        pos_x = wx + (ww - init_w) // 2
        pos_y = wy + (wh - init_h) // 2
        self.root.geometry(f"{init_w}x{init_h}+{pos_x}+{pos_y}")
        self.root.minsize(540, 560)
        self.root.resizable(True, True)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._fallback_minimized = False
        self._is_maximized = False
        self._normal_geometry = f"{init_w}x{init_h}+{pos_x}+{pos_y}"
        self._preview_photo = None
        self._preview_photo_size = (0, 0)
        self._last_preview_ts = 0.0
        self._preview_active = True
        self._preview_capturer = ScreenPreviewCapturer()
        self._preview_size = (800, 450)
        self._latest_ppm = None
        self._latest_pil = None
        self._last_pil_res = None
        self._preview_frame_seq = 0
        self._rendered_frame_seq = -1
        self._preview_lock = threading.Lock()
        self._preview_thread_stop = threading.Event()
        self._preview_img_id = None
        self._source_scale = 1.0
        self._source_ox = 0.0
        self._source_oy = 0.0
        self._source_selected = False
        self._drag_mode = None  # None | 'move' | 'nw' | 'ne' | 'sw' | 'se'
        self._drag_start = None
        self._source_menu_popup = None
        self._app_icon_img = None
        self._apply_icon(self.root)
        apply_dark_titlebar(self.root)

        self._drag_x = 0
        self._drag_y = 0
        self._last_rec_sec = -1
        self._last_rec_live_text = ""

        self.ffmpeg_bin = None
        self.editor_path = None

        self.session = None
        self.badge = None
        self.busy = False
        self.hotkey_tid = None
        self.last_saved_path = None
        self.last_perf_summary = None
        self.settings_win = None

        self.preview_pa = None
        self.preview_mic = None
        self.preview_sys = None

        self.sampler = None
        self._baseline_samples = deque(maxlen=5)
        self._last_baseline_ts = 0.0

        mon_count = get_monitor_count()
        self.mon_opts = [
            "Monitor 0 (Principal)" if i == 0 else f"Monitor {i}"
            for i in range(mon_count)
        ]

        default_out = os.path.join(os.path.expanduser("~"), "Videos", "Gameplays")
        self.output_dir = tk.StringVar(value=default_out)
        self.preset_var = tk.StringVar(value=DEFAULT_PRESET)
        self.monitor_var = tk.StringVar(value=self.mon_opts[0])
        self.mic_gain_var = tk.DoubleVar(value=5.0)
        self.mic_enhance_var = tk.BooleanVar(value=True)
        self.show_badge_var = tk.BooleanVar(value=True)
        self.show_screen_var = tk.BooleanVar(value=True)
        self.mic_muted_var = tk.BooleanVar(value=False)
        self.sys_muted_var = tk.BooleanVar(value=False)
        self.perf_monitor_var = tk.BooleanVar(value=DEFAULT_PERF_MONITOR)
        self.profile_name_var = tk.StringVar(value="")
        self.show_profile_var = tk.BooleanVar(value=True)
        self.show_profile_in_video_var = tk.BooleanVar(value=True)
        self.profile_pos_var = tk.StringVar(value="Inferior esquerdo")
        self.profile_size_var = tk.StringVar(value="Médio")
        self.badge_pos_var = tk.StringVar(value="Superior direito")
        self._avatar_lg_photo = None
        self._avatar_sm_photo = None
        self._overlay_preview_photo = None
        self._profile_overlay_path = None
        self._profile_expanded = True
        self._profile_collapse_job = None
        self._profile_anim_job = None
        self._profile_pill_photo = None
        self._profile_cur_w = 34
        self._profile_full_w = 140
        self._profile_min_w = 34
        self._profile_h = 32
        self._profile_text_full = ""
        self._profile_has_avatar = False
        self._profile_initials = "?"
        self._profile_pill_cache = {}
        self.update_url_var = tk.StringVar(value=DEFAULT_UPDATE_MANIFEST_URL)
        self._update_busy = False
        self._pending_update = None
        self._update_spinner_idx = 0
        self._update_spinner_job = None
        self._update_progress_pct = None
        self._ui_queue = queue.Queue()

        self._load_config()
        self._build_shell()
        self._build_ready_view()
        self._build_recording_view()
        self._build_saved_view()
        self._show_view("ready")
        self._set_preview_visible(True)

        self.root.bind("<Unmap>", self._on_unmap)
        self.root.bind("<Map>", self._on_map)

        self._start_hotkey_listener()
        self._tick()
        self._preview_render_tick()
        atexit.register(self._force_cleanup)

        # Adia tarefas pesadas (binarios, limpeza de %TEMP%, WASAPI/PyAudio e preview)
        # para depois da janela aparecer na tela (cold start mais rapido).
        self.root.after(40, self._deferred_init)
        # Checagem silenciosa de atualizacoes apos abrir a janela
        self.root.after(2000, self._check_update_in_background)

    def _deferred_init(self):
        auto_editor_dirs = (
            AUTO_EDITOR_DIR,
            os.path.join(AUTO_EDITOR_DIR, "dist"),
        )
        self.ffmpeg_bin = (
            find_binary("ffmpeg.exe", extra_dirs=auto_editor_dirs)
            or find_binary("ffmpeg", extra_dirs=auto_editor_dirs)
        )
        self.editor_path = find_binary("AutoEditor.exe", extra_dirs=auto_editor_dirs)
        if not self.ffmpeg_bin and hasattr(self, "folder_label"):
            self.folder_label.configure(text="FFmpeg não encontrado", fg=ACCENT)

        threading.Thread(target=cleanup_stale_temp_dirs, daemon=True).start()
        self._start_preview_thread()

        def init_audio():
            self.sampler = WinMetricsSampler()
            self._ui_queue.put(self._start_preview_monitor)

        threading.Thread(target=init_audio, daemon=True).start()
        self.root.after(200, self._rebuild_profile_overlay)

    def _on_unmap(self, event):
        if event.widget is self.root and hasattr(self, "help_tooltip"):
            self.help_tooltip.hide()

    def _get_hwnd(self):
        return user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()

    def _is_minimized_win(self):
        if self.root.state() == "iconic":
            return True
        try:
            return bool(user32.IsIconic(self._get_hwnd()))
        except Exception:
            return False

    def _apply_icon(self, window):
        ico_path = resource_path("icone-gravador.ico")
        png_path = resource_path("icone-gravador.png")
        if os.path.isfile(ico_path):
            try:
                window.iconbitmap(ico_path)
                return
            except Exception:
                pass
        if os.path.isfile(png_path):
            try:
                if self._app_icon_img is None:
                    self._app_icon_img = tk.PhotoImage(file=png_path)
                window.iconphoto(True, self._app_icon_img)
            except Exception:
                pass

    def _on_map(self, event):
        return

    def _minimize_window(self):
        if hasattr(self, "help_tooltip"):
            self.help_tooltip.hide()
        try:
            hwnd = self._get_hwnd()
            style = user32.GetWindowLongW(hwnd, GWL_STYLE)
            user32.SetWindowLongW(
                hwnd, GWL_STYLE, (style & ~WS_CAPTION) | WS_MINIMIZEBOX | WS_SYSMENU
            )
            user32.SetWindowPos(
                hwnd, 0, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            )
            user32.ShowWindow(hwnd, SW_MINIMIZE)
            if not user32.IsIconic(hwnd):
                raise RuntimeError("ShowWindow nao minimizou")
        except Exception:
            try:
                self._fallback_minimized = True
                self.root.overrideredirect(False)
                self.root.iconify()
            except Exception:
                self._fallback_minimized = False

    def _setup_taskbar(self):
        try:
            self.root.update_idletasks()
            hwnd = self._get_hwnd()
            ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ex_style = (ex_style & ~WS_EX_TOOLWINDOW) | WS_EX_APPWINDOW
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex_style)
            style = user32.GetWindowLongW(hwnd, GWL_STYLE)
            style = (style & ~WS_CAPTION) | WS_MINIMIZEBOX | WS_SYSMENU
            user32.SetWindowLongW(hwnd, GWL_STYLE, style)
            user32.SetWindowPos(
                hwnd, 0, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            )
            self.root.withdraw()
            self.root.deiconify()
            self._apply_icon(self.root)
        except Exception:
            pass

    def _load_config(self):
        cfg_path = CONFIG_PATH if os.path.isfile(CONFIG_PATH) else LEGACY_CONFIG_PATH
        if not os.path.isfile(cfg_path):
            return
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            out_dir = cfg.get("output_dir")
            if isinstance(out_dir, str) and out_dir.strip():
                self.output_dir.set(out_dir.strip())
            preset = cfg.get("preset")
            if preset in PRESETS:
                self.preset_var.set(preset)
            elif preset in PRESET_ALIASES:
                self.preset_var.set(PRESET_ALIASES[preset])
            mon_idx = cfg.get("monitor_idx")
            if isinstance(mon_idx, int) and 0 <= mon_idx < len(self.mon_opts):
                self.monitor_var.set(self.mon_opts[mon_idx])
            if isinstance(cfg.get("mic_gain_db"), (int, float)):
                self.mic_gain_var.set(max(0.0, min(24.0, float(cfg["mic_gain_db"]))))
            if isinstance(cfg.get("mic_enhance"), bool):
                self.mic_enhance_var.set(cfg["mic_enhance"])
            if isinstance(cfg.get("show_badge"), bool):
                self.show_badge_var.set(cfg["show_badge"])
            if isinstance(cfg.get("show_screen"), bool):
                self.show_screen_var.set(cfg["show_screen"])
            if isinstance(cfg.get("mic_muted"), bool):
                self.mic_muted_var.set(cfg["mic_muted"])
            if isinstance(cfg.get("sys_muted"), bool):
                self.sys_muted_var.set(cfg["sys_muted"])
            if isinstance(cfg.get("source_scale"), (int, float)):
                self._source_scale = max(0.2, min(3.0, float(cfg["source_scale"])))
            if isinstance(cfg.get("source_ox"), (int, float)):
                self._source_ox = max(-1.5, min(1.5, float(cfg["source_ox"])))
            if isinstance(cfg.get("source_oy"), (int, float)):
                self._source_oy = max(-1.5, min(1.5, float(cfg["source_oy"])))
            if isinstance(cfg.get("perf_monitor"), bool):
                self.perf_monitor_var.set(cfg["perf_monitor"])
            prof_name = cfg.get("profile_name")
            if isinstance(prof_name, str):
                self.profile_name_var.set(prof_name.strip()[:24])
            if isinstance(cfg.get("show_profile"), bool):
                self.show_profile_var.set(cfg["show_profile"])
            if isinstance(cfg.get("show_profile_in_video"), bool):
                self.show_profile_in_video_var.set(cfg["show_profile_in_video"])
            if cfg.get("profile_pos") in OVERLAY_POSITIONS:
                self.profile_pos_var.set(cfg["profile_pos"])
            if cfg.get("profile_size") in OVERLAY_SIZES:
                self.profile_size_var.set(cfg["profile_size"])
            if cfg.get("badge_pos") in OVERLAY_POSITIONS:
                self.badge_pos_var.set(cfg["badge_pos"])
            update_url = cfg.get("update_url")
            if isinstance(update_url, str):
                self.update_url_var.set(update_url.strip())
            if cfg_path == LEGACY_CONFIG_PATH:
                self._save_config()
        except Exception:
            pass

    def _save_config(self):
        try:
            os.makedirs(APP_DATA_DIR, exist_ok=True)
            data = {
                "output_dir": self.output_dir.get().strip(),
                "preset": self.preset_var.get(),
                "monitor_idx": self._selected_monitor_idx(),
                "mic_gain_db": round(float(self.mic_gain_var.get()), 1),
                "mic_enhance": bool(self.mic_enhance_var.get()),
                "show_badge": bool(self.show_badge_var.get()),
                "show_screen": bool(self.show_screen_var.get()),
                "mic_muted": bool(self.mic_muted_var.get()),
                "sys_muted": bool(self.sys_muted_var.get()),
                "source_scale": round(float(self._source_scale), 3),
                "source_ox": round(float(self._source_ox), 3),
                "source_oy": round(float(self._source_oy), 3),
                "perf_monitor": bool(self.perf_monitor_var.get()),
                "profile_name": self.profile_name_var.get().strip()[:24],
                "show_profile": bool(self.show_profile_var.get()),
                "show_profile_in_video": bool(self.show_profile_in_video_var.get()),
                "profile_pos": self.profile_pos_var.get(),
                "profile_size": self.profile_size_var.get(),
                "badge_pos": self.badge_pos_var.get(),
                "update_url": self.update_url_var.get().strip(),
            }
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _selected_monitor_idx(self):
        try:
            return int(self.monitor_var.get().split()[1])
        except Exception:
            return 0

    def _start_drag(self, event):
        if hasattr(self, "help_tooltip"):
            self.help_tooltip.hide()
        self._drag_x = event.x_root - self.root.winfo_x()
        self._drag_y = event.y_root - self.root.winfo_y()

    def _toggle_maximize(self):
        if hasattr(self, "help_tooltip"):
            self.help_tooltip.hide()
        if not self._is_maximized:
            self._normal_geometry = self.root.geometry()
            wx, wy, ww, wh = get_work_area()
            self.root.geometry(f"{ww}x{wh}+{wx}+{wy}")
            self._is_maximized = True
            if hasattr(self, "max_btn"):
                self.max_btn.configure(text="❐")
            self._set_preview_visible(True)
        else:
            self._is_maximized = False
            self.root.geometry(self._normal_geometry or "360x440")
            if hasattr(self, "max_btn"):
                self.max_btn.configure(text="□")
            self._set_preview_visible(False)

    def _set_preview_visible(self, visible):
        self._preview_active = bool(visible)
        if not hasattr(self, "preview_stage"):
            return
        if visible:
            if not self.preview_stage.winfo_manager():
                self.preview_stage.pack(fill="both", expand=True, pady=(6, 0), before=self.ready_controls_row)
            self._last_preview_ts = 0.0
        else:
            self.preview_stage.pack_forget()
            self._preview_photo = None
            self._preview_photo_size = (0, 0)
            with self._preview_lock:
                self._latest_ppm = None
                self._latest_pil = None
            if hasattr(self, "preview_canvas") and self._preview_img_id:
                self.preview_canvas.itemconfigure(self._preview_img_id, state="hidden")
                self.preview_canvas.itemconfigure(self.preview_placeholder_id, state="normal")

    def _start_preview_thread(self):
        def loop():
            target_dt = 0.033  # ~30 FPS
            while not self._preview_thread_stop.is_set():
                if not self._preview_active or self.session or not self.show_screen_var.get():
                    time.sleep(0.10)
                    continue
                if not self.views["ready"].winfo_ismapped() or self._is_minimized_win():
                    time.sleep(0.12)
                    continue
                cw, ch = self._preview_size
                if cw < 120 or ch < 80:
                    time.sleep(0.08)
                    continue
                t0 = time.perf_counter()
                selected_target = self.monitor_var.get().strip()
                win_title = (
                    selected_target[len("Janela: "):].strip()
                    if selected_target.startswith("Janela: ")
                    else None
                )
                if ImageTk is not None:
                    res = self._preview_capturer.capture_pil(
                        self._selected_monitor_idx(), min(cw, 960), min(ch, 540),
                        window_title=win_title,
                        source_scale=self._source_scale,
                        source_ox=self._source_ox,
                        source_oy=self._source_oy,
                    )
                    if res:
                        with self._preview_lock:
                            self._latest_pil = res
                            self._preview_frame_seq += 1
                else:
                    res = self._preview_capturer.capture_ppm(
                        self._selected_monitor_idx(), min(cw, 960), min(ch, 540),
                        window_title=win_title,
                    )
                    if res:
                        with self._preview_lock:
                            self._latest_ppm = res
                            self._preview_frame_seq += 1
                dt = time.perf_counter() - t0
                sleep_s = target_dt - dt
                if sleep_s > 0.002:
                    time.sleep(sleep_s)

        threading.Thread(target=loop, daemon=True).start()

    def _render_screen_preview(self):
        if not self._preview_active or not hasattr(self, "preview_canvas"):
            return
        if not self.show_screen_var.get():
            if self._preview_img_id is not None:
                self.preview_canvas.itemconfigure(self._preview_img_id, state="hidden")
            self.preview_canvas.itemconfigure(
                self.preview_placeholder_id, text="Tela oculta", state="normal"
            )
            return

        with self._preview_lock:
            seq = self._preview_frame_seq
            if seq == self._rendered_frame_seq:
                return
            pil_res = self._latest_pil if self._latest_pil is not None else self._last_pil_res
            ppm_res = self._latest_ppm
            if self._latest_pil is not None:
                self._last_pil_res = self._latest_pil
            self._latest_pil = None
            self._latest_ppm = None
            self._rendered_frame_seq = seq

        cw = int(self.preview_canvas.winfo_width())
        ch = int(self.preview_canvas.winfo_height())
        if cw < 120 or ch < 80:
            return

        if pil_res is not None and ImageTk is not None:
            pil_img, pw, ph = pil_res
            try:
                if self._preview_photo is None or self._preview_photo_size != (pw, ph) or not isinstance(self._preview_photo, ImageTk.PhotoImage):
                    self._preview_photo = ImageTk.PhotoImage(pil_img)
                    self._preview_photo_size = (pw, ph)
                    if self._preview_img_id is None:
                        self._preview_img_id = self.preview_canvas.create_image(
                            cw // 2, ch // 2, image=self._preview_photo, anchor="center", tags="preview_img"
                        )
                        self.preview_canvas.tag_lower(self._preview_img_id)
                    else:
                        self.preview_canvas.itemconfigure(self._preview_img_id, image=self._preview_photo, state="normal")
                else:
                    self._preview_photo.paste(pil_img)
                    self.preview_canvas.itemconfigure(self._preview_img_id, state="normal")
                self.preview_canvas.coords(self._preview_img_id, cw // 2, ch // 2)
            except Exception:
                return
        elif ppm_res is not None:
            ppm_bytes, pw, ph = ppm_res
            try:
                photo = tk.PhotoImage(data=ppm_bytes)
            except Exception:
                return
            self._preview_photo = photo
            self._preview_photo_size = (pw, ph)
            if self._preview_img_id is None:
                self._preview_img_id = self.preview_canvas.create_image(
                    cw // 2, ch // 2, image=photo, anchor="center", tags="preview_img"
                )
                self.preview_canvas.tag_lower(self._preview_img_id)
            else:
                self.preview_canvas.coords(self._preview_img_id, cw // 2, ch // 2)
                self.preview_canvas.itemconfigure(self._preview_img_id, image=photo, state="normal")
        else:
            return

        self.preview_canvas.itemconfigure(self.preview_placeholder_id, state="hidden")
        if hasattr(self, "preview_res_bg_id") and hasattr(self, "preview_res_txt_id"):
            self.preview_canvas.tag_raise(self.preview_res_bg_id)
            self.preview_canvas.tag_raise(self.preview_res_txt_id)
        if hasattr(self, "preview_profile_id"):
            self.preview_canvas.tag_raise(self.preview_profile_id)
        if hasattr(self, "preview_time_badge_id"):
            self.preview_canvas.tag_raise(self.preview_time_badge_id)
        self._redraw_transform_box()

    def _preview_render_tick(self):
        if self._preview_active and not self.session:
            if self.views["ready"].winfo_ismapped() and not self._is_minimized_win():
                self._render_screen_preview()
        try:
            self.root.after(25, self._preview_render_tick)
        except tk.TclError:
            pass

    def _do_drag(self, event):
        if self._is_maximized:
            return
        self.root.geometry(f"+{event.x_root - self._drag_x}+{event.y_root - self._drag_y}")

    def _build_shell(self):
        # Header limpo: pilula de perfil animada a esquerda, engrenagem Boxicons a direita e update ao lado
        self.app_header = tk.Frame(self.root, bg=BG, height=44)
        self.app_header.pack(fill="x", padx=24, pady=(10, 0))

        # Pilula de perfil com bordas arredondadas anti-aliased (sem bordas pixeladas)
        self.header_profile_canvas = tk.Canvas(
            self.app_header, width=self._profile_min_w, height=self._profile_h,
            bg=BG, highlightthickness=0, cursor="hand2",
        )
        self._profile_bg_img_id = self.header_profile_canvas.create_image(
            0, 0, anchor="nw", state="hidden",
        )
        self._profile_av_circle_id = self.header_profile_canvas.create_oval(
            4, 4, 28, 28, fill=SURFACE_HOVER, outline="",
        )
        self._profile_av_txt_id = self.header_profile_canvas.create_text(
            16, 16, text="?", fill=MUTED, font=("Segoe UI", 8, "bold"),
        )
        self._profile_av_img_id = self.header_profile_canvas.create_image(
            16, 16, anchor="center", state="hidden",
        )
        self._profile_text_id = self.header_profile_canvas.create_text(
            36, self._profile_h // 2, text="", fill=TEXT,
            font=("Segoe UI", 9, "bold"), anchor="w",
        )
        self.header_profile_canvas.bind("<Button-1>", lambda e: self._open_settings())
        self.header_profile_canvas.bind("<Enter>", lambda e: self._on_profile_hover(True))
        self.header_profile_canvas.bind("<Leave>", lambda e: self._on_profile_hover(False))

        self._cog_icon_muted = render_icon("cog", size=20, color=MUTED)
        self._cog_icon_white = render_icon("cog", size=20, color=WHITE)
        self.header_gear_btn = tk.Label(
            self.app_header, image=self._cog_icon_muted, bg=BG,
            padx=4, pady=2, cursor="hand2",
        )
        self.header_gear_btn.pack(side="right")
        self.header_gear_btn.bind("<Button-1>", lambda e: self._open_settings())
        self.header_gear_btn.bind("<Enter>", lambda e: self.header_gear_btn.configure(image=self._cog_icon_white))
        self.header_gear_btn.bind("<Leave>", lambda e: self.header_gear_btn.configure(image=self._cog_icon_muted))

        self._refresh_profile_ui(schedule_collapse=True)

        self.update_pill = tk.Canvas(
            self.app_header, width=182, height=30, bg=BG,
            highlightthickness=0, cursor="hand2",
        )
        self._draw_pill(self.update_pill, 182, 30, ACCENT)
        self.update_spinner_id = self.update_pill.create_arc(
            16, 8, 30, 22, start=0, extent=250, style="arc",
            outline=TEXT, width=2, state="hidden",
        )
        self.update_pill_text = self.update_pill.create_text(
            91, 15, text="Atualização disponível", fill=WHITE, font=("Segoe UI", 9, "bold"),
        )
        self.update_pill.bind("<Button-1>", lambda e: self._on_banner_update_click())
        self.update_pill.bind(
            "<Enter>",
            lambda e: None if self._update_busy else self._recolor_pill(self.update_pill, ACCENT_HOVER),
        )
        self.update_pill.bind(
            "<Leave>",
            lambda e: None if self._update_busy else self._recolor_pill(self.update_pill, ACCENT),
        )

        self.container = tk.Frame(self.root, bg=BG)
        self.container.pack(fill="both", expand=True)
        self.views = {}

    def _build_ready_view(self):
        frame = tk.Frame(self.container, bg=BG, padx=24, pady=6)
        self.views["ready"] = frame

        # Icones em cache (estilo Boxicons anti-aliased)
        self._ic_mic_on = render_icon("microphone", 18, TEXT)
        self._ic_mic_off = render_icon("microphone-slash", 18, ACCENT)
        self._ic_vol_on = render_icon("volume", 17, TEXT)
        self._ic_vol_off = render_icon("volume-mute", 17, MUTED)
        self._ic_eye_on = render_icon("eye", 17, TEXT)
        self._ic_eye_off = render_icon("eye-closed", 17, MUTED)
        self._ic_desktop = render_icon("desktop", 16, MUTED)
        self._ic_time = render_icon("time", 16, MUTED)
        self._ic_user = render_icon("user", 16, MUTED)
        self._ic_menu = render_icon("menu", 16, MUTED)
        self._ic_menu_hover = render_icon("menu", 16, WHITE)

        # Stage: previa ao vivo centralizada (audio movido para a janela Audio abaixo)
        self.preview_stage = tk.Frame(frame, bg=BG)

        self.preview_frame = tk.Frame(self.preview_stage, bg=BG)
        self.preview_frame.pack(fill="both", expand=True)

        self.preview_canvas = tk.Canvas(
            self.preview_frame, bg="#000000",
            highlightbackground=BORDER, highlightthickness=1,
        )
        self.preview_canvas.place(relx=0.5, rely=0.5, anchor="center", width=640, height=360)
        self.preview_frame.bind("<Configure>", self._on_preview_stage_configure)
        self.preview_placeholder_id = self.preview_canvas.create_text(
            200, 120, text="Prévia ao vivo", fill=MUTED, font=("Segoe UI", 11),
        )
        self.preview_res_bg_id = self.preview_canvas.create_rectangle(
            0, 0, 1, 1, fill="#0B0B0D", outline="",
        )
        self.preview_res_txt_id = self.preview_canvas.create_text(
            0, 0, text="", fill=MUTED, font=("Consolas", 8), anchor="se",
        )
        self.preview_profile_id = self.preview_canvas.create_image(
            0, 0, anchor="sw", state="hidden",
        )
        self._preview_time_badge_photo = self._build_preview_time_badge_photo()
        self.preview_time_badge_id = self.preview_canvas.create_image(
            0, 0, anchor="ne", state="hidden",
        )
        self.preview_canvas.bind("<Configure>", self._on_preview_configure)
        self.preview_canvas.bind("<Button-1>", self._on_preview_press)
        self.preview_canvas.bind("<B1-Motion>", self._on_preview_drag)
        self.preview_canvas.bind("<ButtonRelease-1>", self._on_preview_release)
        self.preview_canvas.bind("<Double-Button-1>", self._on_preview_reset_transform)
        self._layout_preview_time_badge()

        # Linha principal: tempo | botao Gravar | atalho (sempre com gap da previa)
        self.ready_controls_row = tk.Frame(frame, bg=BG)
        self.ready_controls_row.pack(pady=(12, 12))

        self.ready_timer_lbl = tk.Label(
            self.ready_controls_row, text="00:00", bg=BG, fg=MUTED,
            font=("Segoe UI", 11),
        )
        self.ready_timer_lbl.pack(side="left", padx=(0, 18))

        self.start_pill = tk.Canvas(
            self.ready_controls_row, width=136, height=44, bg=BG,
            highlightthickness=0, cursor="hand2",
        )
        self._draw_pill(self.start_pill, 136, 44, ACCENT)
        self.start_pill_text = self.start_pill.create_text(
            68, 22, text="Gravar", fill=WHITE, font=("Segoe UI", 12, "bold"),
        )
        self.start_pill.pack(side="left")
        self.start_pill.bind("<Button-1>", lambda e: self._on_start_click())
        self.start_pill.bind(
            "<Enter>", lambda e: self._recolor_pill(self.start_pill, ACCENT_HOVER)
        )
        self.start_pill.bind(
            "<Leave>", lambda e: self._recolor_pill(self.start_pill, ACCENT)
        )

        self.ready_hotkey_lbl = tk.Label(
            self.ready_controls_row, text="F9", bg=BG, fg=MUTED,
            font=("Segoe UI", 10),
        )
        self.ready_hotkey_lbl.pack(side="left", padx=(18, 0))

        # Dois blocos estilo OBS simplificado: Tela | Audio
        dock_row = tk.Frame(frame, bg=BG)
        dock_row.pack(fill="x", pady=(0, 8))
        dock_row.grid_columnconfigure(0, weight=1, uniform="dock")
        dock_row.grid_columnconfigure(1, weight=1, uniform="dock")

        # --- Bloco 1: Tela ---
        screen_card = tk.Frame(
            dock_row, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1,
        )
        screen_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        screen_hdr = tk.Frame(screen_card, bg=SURFACE, padx=12, pady=10)
        screen_hdr.pack(fill="x")
        tk.Label(
            screen_hdr, text="Tela", bg=SURFACE, fg=TEXT,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left")

        tk.Frame(screen_card, bg=BORDER, height=1).pack(fill="x")

        screen_list = tk.Frame(screen_card, bg=SURFACE, padx=10, pady=6)
        screen_list.pack(fill="both", expand=True)

        self._screen_eye_btns = {}
        self._screen_row_lbls = {}

        def _add_screen_item(key, icon_img, label_text, var, on_toggle, show_menu=False):
            row = tk.Frame(screen_list, bg=SURFACE, pady=5, padx=4)
            row.pack(fill="x")
            tk.Label(row, image=icon_img, bg=SURFACE).pack(side="left", padx=(0, 8))
            lbl = tk.Label(
                row, text=label_text, bg=SURFACE, fg=TEXT,
                font=("Segoe UI", 9), anchor="w", width=1,
            )
            lbl.pack(side="left", fill="x", expand=True)
            eye = tk.Label(row, image=self._ic_eye_on, bg=SURFACE, cursor="hand2", padx=4)
            eye.pack(side="right")

            if show_menu:
                menu_btn = tk.Label(row, image=self._ic_menu, bg=SURFACE, cursor="hand2", padx=6)
                menu_btn.pack(side="right")
                menu_btn.bind("<Enter>", lambda e, b=menu_btn: b.configure(image=self._ic_menu_hover))
                menu_btn.bind("<Leave>", lambda e, b=menu_btn: b.configure(image=self._ic_menu))
                menu_btn.bind("<Button-1>", lambda e, b=menu_btn: self._open_source_menu(b))

            def _toggle(_e=None):
                var.set(not var.get())
                on_toggle()
                self._sync_dock_ui()
                self._save_config()

            eye.bind("<Button-1>", _toggle)
            self._screen_eye_btns[key] = (eye, var)
            self._screen_row_lbls[key] = lbl

        _add_screen_item(
            "screen", self._ic_desktop, "Monitor", self.show_screen_var,
            self._on_screen_visibility_toggle, show_menu=True,
        )
        _add_screen_item(
            "badge", self._ic_time, "Tempo de gravação", self.show_badge_var,
            self._layout_preview_time_badge,
        )
        _add_screen_item(
            "profile", self._ic_user, "Perfil", self.show_profile_in_video_var,
            self._layout_preview_profile,
        )

        # --- Bloco 2: Audio ---
        audio_card = tk.Frame(
            dock_row, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1,
        )
        audio_card.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        audio_hdr = tk.Frame(audio_card, bg=SURFACE, padx=12, pady=10)
        audio_hdr.pack(fill="x")
        tk.Label(
            audio_hdr, text="Áudio", bg=SURFACE, fg=TEXT,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left")
        tk.Label(
            audio_hdr, text="Faixas separadas", bg=SURFACE, fg=MUTED,
            font=("Segoe UI", 8),
        ).pack(side="right")

        tk.Frame(audio_card, bg=BORDER, height=1).pack(fill="x")

        audio_list = tk.Frame(audio_card, bg=SURFACE, padx=12, pady=10)
        audio_list.pack(fill="both", expand=True)

        # Faixa Microfone
        mic_row = tk.Frame(audio_list, bg=SURFACE)
        mic_row.pack(fill="x", pady=(2, 12))
        self.dock_mic_btn = tk.Label(mic_row, image=self._ic_mic_on, bg=SURFACE, cursor="hand2")
        self.dock_mic_btn.pack(side="left", padx=(0, 8))
        self.dock_mic_btn.bind("<Button-1>", lambda e: self._toggle_mic_mute())
        mic_meta = tk.Frame(mic_row, bg=SURFACE)
        mic_meta.pack(side="left", fill="x", expand=True)
        self.dock_mic_lbl = tk.Label(
            mic_meta, text="Microfone", bg=SURFACE, fg=TEXT,
            font=("Segoe UI", 9), anchor="w",
        )
        self.dock_mic_lbl.pack(fill="x")
        self.dock_mic_bar = MinimalBar(mic_meta, height=4)
        self.dock_mic_bar.configure(bg=SURFACE)
        self.dock_mic_bar.pack(fill="x", pady=(4, 0))

        # Faixa Som do PC
        sys_row = tk.Frame(audio_list, bg=SURFACE)
        sys_row.pack(fill="x")
        self.dock_sys_btn = tk.Label(sys_row, image=self._ic_vol_on, bg=SURFACE, cursor="hand2")
        self.dock_sys_btn.pack(side="left", padx=(0, 8))
        self.dock_sys_btn.bind("<Button-1>", lambda e: self._toggle_sys_mute())
        sys_meta = tk.Frame(sys_row, bg=SURFACE)
        sys_meta.pack(side="left", fill="x", expand=True)
        self.dock_sys_lbl = tk.Label(
            sys_meta, text="Som do PC", bg=SURFACE, fg=TEXT,
            font=("Segoe UI", 9), anchor="w",
        )
        self.dock_sys_lbl.pack(fill="x")
        self.dock_sys_bar = MinimalBar(sys_meta, height=4)
        self.dock_sys_bar.configure(bg=SURFACE)
        self.dock_sys_bar.pack(fill="x", pady=(4, 0))

        self._sync_dock_ui()
        self._refresh_ready_meta()

    def _on_screen_visibility_toggle(self):
        if self.show_screen_var.get():
            with self._preview_lock:
                self._rendered_frame_seq = -1
            self.preview_canvas.itemconfigure(self.preview_placeholder_id, text="Prévia ao vivo")
        else:
            if self._preview_img_id is not None:
                self.preview_canvas.itemconfigure(self._preview_img_id, state="hidden")
            self.preview_canvas.itemconfigure(
                self.preview_placeholder_id, text="Tela oculta", state="normal"
            )

    def _toggle_mic_mute(self):
        self.mic_muted_var.set(not self.mic_muted_var.get())
        self._sync_dock_ui()
        self._save_config()

    def _toggle_sys_mute(self):
        self.sys_muted_var.set(not self.sys_muted_var.get())
        self._sync_dock_ui()
        self._save_config()

    def _sync_dock_ui(self):
        mic_muted = bool(self.mic_muted_var.get())
        sys_muted = bool(self.sys_muted_var.get())
        if hasattr(self, "dock_mic_btn"):
            self.dock_mic_btn.configure(image=self._ic_mic_off if mic_muted else self._ic_mic_on)
            self.dock_mic_lbl.configure(fg=MUTED if mic_muted else TEXT)
            if mic_muted:
                self.dock_mic_bar.set_paused(True)
        if hasattr(self, "dock_sys_btn"):
            self.dock_sys_btn.configure(image=self._ic_vol_off if sys_muted else self._ic_vol_on)
            self.dock_sys_lbl.configure(fg=MUTED if sys_muted else TEXT)
            if sys_muted:
                self.dock_sys_bar.set_paused(True)
        if hasattr(self, "_screen_eye_btns"):
            for key, (eye, var) in self._screen_eye_btns.items():
                on = bool(var.get())
                eye.configure(image=self._ic_eye_on if on else self._ic_eye_off)
                self._screen_row_lbls[key].configure(fg=TEXT if on else MUTED)
            # Atualiza o rotulo de Monitor usando o espaco real disponivel (sem corte fixo em 22 chars)
            if "screen" in self._screen_row_lbls:
                sel = (self.monitor_var.get() or "").strip()
                lbl = self._screen_row_lbls["screen"]
                if sel.startswith("Janela: "):
                    wname = sel[len("Janela: "):].strip()
                    lbl.configure(text=wname)
                else:
                    lbl.configure(text=sel or "Monitor")
        self._layout_preview_time_badge()

    def _close_source_menu(self):
        if self._source_menu_popup:
            try:
                self._source_menu_popup.destroy()
            except Exception:
                pass
            self._source_menu_popup = None

    def _open_source_menu(self, anchor_widget):
        if self._source_menu_popup and self._source_menu_popup.winfo_exists():
            self._close_source_menu()
            return
        wins = [f"Janela: {t}" for t in list_open_windows()]
        options = [*self.mon_opts, *wins]
        if not options:
            return

        anchor_widget.update_idletasks()
        x = anchor_widget.winfo_rootx() - 180
        y = anchor_widget.winfo_rooty() + anchor_widget.winfo_height() + 4

        popup = tk.Toplevel(self.root)
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)
        popup.configure(bg=BORDER)
        self._source_menu_popup = popup

        inner = tk.Frame(popup, bg=SURFACE)
        inner.pack(padx=1, pady=1, fill="both", expand=True)

        tk.Label(
            inner, text="Selecionar tela ou janela", bg=SURFACE, fg=MUTED,
            font=("Segoe UI", 8, "bold"), anchor="w", padx=10, pady=6,
        ).pack(fill="x")
        tk.Frame(inner, bg=BORDER, height=1).pack(fill="x")

        current = self.monitor_var.get()
        for val in options[:14]:
            is_sel = (val == current)
            item_bg = SURFACE_HOVER if is_sel else SURFACE
            disp = val if len(val) <= 38 else (val[:37] + "…")
            lbl = tk.Label(
                inner, text=disp, bg=item_bg,
                fg=WHITE if is_sel else TEXT,
                font=("Segoe UI", 9, "bold" if is_sel else "normal"),
                anchor="w", padx=10, pady=6, cursor="hand2",
            )
            lbl.pack(fill="x")
            lbl.bind("<Enter>", lambda e, l=lbl: l.configure(bg="#26262F"))
            lbl.bind("<Leave>", lambda e, l=lbl, b=item_bg: l.configure(bg=b))
            lbl.bind("<Button-1>", lambda e, v=val: self._select_capture_source(v))

        popup.update_idletasks()
        pw = max(240, popup.winfo_reqwidth())
        ph = popup.winfo_reqheight()
        sh = popup.winfo_screenheight()
        sw = popup.winfo_screenwidth()
        x = max(8, min(x, sw - pw - 8))
        if y + ph > sh - 12:
            y = max(8, anchor_widget.winfo_rooty() - ph - 4)
        popup.geometry(f"{pw}x{ph}+{x}+{y}")
        popup.focus_set()
        popup.bind("<FocusOut>", lambda e: self.root.after(120, self._close_source_menu))
        popup.bind("<Escape>", lambda e: self._close_source_menu())

    def _select_capture_source(self, val):
        self.monitor_var.set(val)
        self._close_source_menu()
        with self._preview_lock:
            self._rendered_frame_seq = -1
        self._sync_dock_ui()
        self._save_config()

    def _transform_bbox(self, cw, ch):
        # Borda abraca exatamente a janela/conteudo capturado (e nao o frame preto inteiro)
        nx, ny, nw, nh = getattr(self._preview_capturer, "last_content_box", (0.0, 0.0, 1.0, 1.0))
        bw = nw * cw
        bh = nh * ch
        cx = (nx + nw / 2.0) * cw + self._source_ox * cw
        cy = (ny + nh / 2.0) * ch + self._source_oy * ch
        sw = bw * self._source_scale
        sh = bh * self._source_scale
        x0 = cx - sw / 2.0
        y0 = cy - sh / 2.0
        return x0, y0, x0 + sw, y0 + sh

    def _redraw_transform_box(self):
        if not hasattr(self, "preview_canvas"):
            return
        self.preview_canvas.delete("transform_ui")
        if not self._source_selected or not self.show_screen_var.get():
            return
        cw = max(1, int(self.preview_canvas.winfo_width()))
        ch = max(1, int(self.preview_canvas.winfo_height()))
        x0, y0, x1, y1 = self._transform_bbox(cw, ch)
        # Borda vermelha e 4 alcas nos cantos (estilo OBS)
        self.preview_canvas.create_rectangle(
            x0, y0, x1, y1, outline=ACCENT, width=2, tags="transform_ui",
        )
        hs = 5
        for cx, cy in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
            self.preview_canvas.create_rectangle(
                cx - hs, cy - hs, cx + hs, cy + hs,
                fill=WHITE, outline=ACCENT, width=1, tags="transform_ui",
            )
        self.preview_canvas.tag_raise("transform_ui")

    def _hit_transform_handle(self, x, y, cw, ch):
        x0, y0, x1, y1 = self._transform_bbox(cw, ch)
        tol = 10
        for name, cx, cy in (("nw", x0, y0), ("ne", x1, y0), ("sw", x0, y1), ("se", x1, y1)):
            if abs(x - cx) <= tol and abs(y - cy) <= tol:
                return name
        if x0 <= x <= x1 and y0 <= y <= y1:
            return "move"
        return None

    def _on_preview_press(self, event):
        if not self.show_screen_var.get():
            return
        cw = max(1, int(self.preview_canvas.winfo_width()))
        ch = max(1, int(self.preview_canvas.winfo_height()))
        hit = self._hit_transform_handle(event.x, event.y, cw, ch)
        if hit is not None:
            self._source_selected = True
            self._drag_mode = hit
            self._drag_start = (
                event.x, event.y, self._source_scale, self._source_ox, self._source_oy, cw, ch,
            )
        else:
            self._source_selected = False
            self._drag_mode = None
            self._drag_start = None
        self._redraw_transform_box()

    def _on_preview_drag(self, event):
        if not self._drag_mode or not self._drag_start:
            return
        sx, sy, base_scale, base_ox, base_oy, cw, ch = self._drag_start
        dx = event.x - sx
        dy = event.y - sy
        if self._drag_mode == "move":
            self._source_ox = max(-1.5, min(1.5, base_ox + dx / max(1, cw)))
            self._source_oy = max(-1.5, min(1.5, base_oy + dy / max(1, ch)))
        else:
            # Redimensionamento proporcional a partir do centro / canto arrastado
            sign_x = 1.0 if "e" in self._drag_mode else -1.0
            sign_y = 1.0 if "s" in self._drag_mode else -1.0
            delta = (dx * sign_x / max(1, cw) + dy * sign_y / max(1, ch))
            self._source_scale = max(0.2, min(3.0, base_scale + delta * 1.4))
        with self._preview_lock:
            self._rendered_frame_seq = -1
        self._render_screen_preview()
        self._redraw_transform_box()

    def _on_preview_release(self, _event):
        if self._drag_mode:
            self._drag_mode = None
            self._drag_start = None
            self._save_config()

    def _on_preview_reset_transform(self, _event=None):
        self._source_scale = 1.0
        self._source_ox = 0.0
        self._source_oy = 0.0
        self._source_selected = True
        with self._preview_lock:
            self._rendered_frame_seq = -1
        self._render_screen_preview()
        self._redraw_transform_box()
        self._save_config()

    def _build_preview_time_badge_photo(self):
        if Image is None or ImageDraw is None or ImageTk is None:
            return None
        w, h, scale = 78, 28, 3
        hi_w, hi_h = w * scale, h * scale
        img = Image.new("RGBA", (hi_w, hi_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle(
            (0, 0, hi_w - 1, hi_h - 1),
            radius=hi_h // 2,
            fill=(20, 20, 22, 232),
            outline=(36, 36, 42, 255),
            width=scale,
        )
        # Ponto vermelho indicador de gravacao
        cx, cy, r = 15 * scale, hi_h // 2, 4 * scale
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(224, 19, 26, 255))
        # Texto "00:00"
        font = None
        for fp in (r"C:\Windows\Fonts\consolab.ttf", r"C:\Windows\Fonts\consola.ttf", r"C:\Windows\Fonts\segoeuib.ttf"):
            if os.path.isfile(fp):
                try:
                    font = ImageFont.truetype(fp, 12 * scale)
                    break
                except Exception:
                    pass
        if font is None:
            font = ImageFont.load_default()
        tb = draw.textbbox((0, 0), "00:00", font=font)
        th = tb[3] - tb[1]
        draw.text(
            (26 * scale - tb[0], (hi_h - th) / 2 - tb[1]),
            "00:00",
            font=font,
            fill=(255, 255, 255, 255),
        )
        return ImageTk.PhotoImage(img.resize((w, h), Image.Resampling.LANCZOS))

    def _layout_preview_time_badge(self, w=None, h=None):
        if not hasattr(self, "preview_canvas") or not hasattr(self, "preview_time_badge_id"):
            return
        if w is None or h is None:
            w = max(1, int(self.preview_canvas.winfo_width()))
            h = max(1, int(self.preview_canvas.winfo_height()))
        show = bool(self.show_badge_var.get()) and bool(getattr(self, "_preview_time_badge_photo", None))
        if not show:
            self.preview_canvas.itemconfigure(self.preview_time_badge_id, state="hidden")
            return
        pad = 14
        pos = self.badge_pos_var.get()
        pos_map = {
            "Superior esquerdo": (pad, pad, "nw"),
            "Superior direito": (w - pad, pad, "ne"),
            "Inferior esquerdo": (pad, h - pad, "sw"),
            "Inferior direito": (w - pad, h - pad, "se"),
        }
        x, y, anc = pos_map.get(pos, (w - pad, pad, "ne"))
        self.preview_canvas.coords(self.preview_time_badge_id, x, y)
        self.preview_canvas.itemconfigure(
            self.preview_time_badge_id, image=self._preview_time_badge_photo, anchor=anc, state="normal"
        )
        self.preview_canvas.tag_raise(self.preview_time_badge_id)

    def _on_preview_stage_configure(self, event):
        avail_w = max(160, int(event.width))
        avail_h = max(90, int(event.height))
        ratio = 16.0 / 9.0
        if avail_w / avail_h > ratio:
            ch = avail_h
            cw = int(ch * ratio)
        else:
            cw = avail_w
            ch = int(cw / ratio)
        self.preview_canvas.place_configure(
            relx=0.5, rely=0.5, anchor="center", width=cw, height=ch
        )

    def _on_preview_configure(self, event):
        w, h = max(1, event.width), max(1, event.height)
        self._preview_size = (w, h)
        self.preview_canvas.coords(self.preview_placeholder_id, w // 2, h // 2)
        if self._preview_img_id:
            self.preview_canvas.coords(self._preview_img_id, w // 2, h // 2)
        self._layout_preview_badge(w, h)
        self._layout_preview_profile(w, h)
        self._layout_preview_time_badge(w, h)
        self._redraw_transform_box()

    def _layout_preview_profile(self, w=None, h=None):
        if not hasattr(self, "preview_canvas") or not hasattr(self, "preview_profile_id"):
            return
        if w is None or h is None:
            w = max(1, int(self.preview_canvas.winfo_width()))
            h = max(1, int(self.preview_canvas.winfo_height()))
        show = bool(self.show_profile_in_video_var.get()) and bool(self._overlay_preview_photo)
        if not show:
            self.preview_canvas.itemconfigure(self.preview_profile_id, state="hidden")
            return
        pad = 14
        pos = self.profile_pos_var.get()
        pos_map = {
            "Superior esquerdo": (pad, pad, "nw"),
            "Superior direito": (w - pad, pad, "ne"),
            "Inferior esquerdo": (pad, h - pad, "sw"),
            "Inferior direito": (w - pad, h - pad, "se"),
        }
        x, y, anc = pos_map.get(pos, (pad, h - pad, "sw"))
        self.preview_canvas.coords(self.preview_profile_id, x, y)
        self.preview_canvas.itemconfigure(
            self.preview_profile_id, image=self._overlay_preview_photo, anchor=anc, state="normal"
        )
        self.preview_canvas.tag_raise(self.preview_profile_id)

    def _layout_preview_badge(self, w=None, h=None):
        if not hasattr(self, "preview_canvas") or not hasattr(self, "preview_res_txt_id"):
            return
        if w is None or h is None:
            w = max(1, int(self.preview_canvas.winfo_width()))
            h = max(1, int(self.preview_canvas.winfo_height()))
        pad = 10
        self.preview_canvas.coords(self.preview_res_txt_id, w - pad, h - pad)
        bbox = self.preview_canvas.bbox(self.preview_res_txt_id)
        if bbox:
            self.preview_canvas.coords(
                self.preview_res_bg_id,
                bbox[0] - 6, bbox[1] - 3, bbox[2] + 6, bbox[3] + 3,
            )

    def _draw_pill(self, canvas, w, h, color):
        r = h // 2
        canvas.create_oval(0, 0, h, h, fill=color, outline="", tags="pill_bg")
        canvas.create_oval(w - h, 0, w, h, fill=color, outline="", tags="pill_bg")
        canvas.create_rectangle(r, 0, w - r, h, fill=color, outline="", tags="pill_bg")

    def _recolor_pill(self, canvas, color):
        canvas.itemconfig("pill_bg", fill=color)

    def _refresh_ready_meta(self):
        if not hasattr(self, "preview_canvas") or not hasattr(self, "preview_res_txt_id"):
            return
        preset = self.preset_var.get()
        w, h, fps = PRESETS.get(preset, PRESETS[DEFAULT_PRESET])
        self.preview_canvas.itemconfigure(
            self.preview_res_txt_id, text=f"{w}×{h} • {fps} fps"
        )
        self._layout_preview_badge()

    def _build_recording_view(self):
        frame = tk.Frame(self.container, bg=BG, padx=26, pady=12)
        self.views["recording"] = frame

        status_row = tk.Frame(frame, bg=BG)
        status_row.pack(pady=(92, 6))
        self.rec_dot = tk.Canvas(status_row, width=10, height=10, bg=BG, highlightthickness=0)
        self.rec_dot_id = self.rec_dot.create_oval(1, 1, 9, 9, fill=ACCENT, outline="")
        self.rec_dot.pack(side="left", padx=(0, 8))
        self.rec_status_lbl = tk.Label(
            status_row, text="Gravando", bg=BG, fg=MUTED, font=("Segoe UI", 10)
        )
        self.rec_status_lbl.pack(side="left")

        self.rec_timer = tk.Label(
            frame, text="00:00", bg=BG, fg=WHITE, font=("Segoe UI", 40, "bold")
        )
        self.rec_timer.pack(pady=(0, 28))

        self.stop_canvas = tk.Canvas(
            frame, width=116, height=116, bg=BG, highlightthickness=0, cursor="hand2"
        )
        self.stop_canvas.create_oval(6, 6, 110, 110, outline=BORDER, width=3)
        self.stop_square = self.stop_canvas.create_rectangle(39, 39, 77, 77, fill=ACCENT, outline="")
        self.stop_canvas.pack(pady=(0, 20))
        self.stop_canvas.bind("<Button-1>", lambda e: self._on_stop_click())
        self.stop_canvas.bind("<Enter>", lambda e: self.stop_canvas.itemconfig(self.stop_square, fill=ACCENT_HOVER))
        self.stop_canvas.bind("<Leave>", lambda e: self.stop_canvas.itemconfig(self.stop_square, fill=ACCENT))

        self.rec_hint = tk.Label(
            frame, text="F9 para parar  •  Ctrl + Shift + P para pausar", bg=BG, fg=MUTED, font=("Segoe UI", 8)
        )
        self.rec_hint.pack(pady=(0, 8))

        # Linha discreta de telemetria temporaria (atualiza a cada 2s se visivel)
        self.rec_live_perf_lbl = tk.Label(
            frame, text="", bg=BG, fg="#6B7280", font=("Consolas", 8)
        )
        self.rec_live_perf_lbl.pack(pady=(0, 24))

        bottom_bars = tk.Frame(frame, bg=BG)
        bottom_bars.pack(side="bottom", fill="x", pady=(0, 18))

        mic_row = tk.Frame(bottom_bars, bg=BG)
        mic_row.pack(fill="x", pady=(0, 10))
        tk.Label(mic_row, text="Microfone", bg=BG, fg=MUTED, font=("Segoe UI", 9), width=11, anchor="w").pack(side="left")
        self.rec_mic_bar = MinimalBar(mic_row, height=4)
        self.rec_mic_bar.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.rec_mic_bar.set_paused(True)

        sys_row = tk.Frame(bottom_bars, bg=BG)
        sys_row.pack(fill="x")
        tk.Label(sys_row, text="Som do PC", bg=BG, fg=MUTED, font=("Segoe UI", 9), width=11, anchor="w").pack(side="left")
        self.rec_sys_bar = MinimalBar(sys_row, height=4)
        self.rec_sys_bar.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.rec_sys_bar.set_paused(True)

    def _build_saved_view(self):
        frame = tk.Frame(self.container, bg=BG, padx=26, pady=12)
        self.views["saved"] = frame

        check_canvas = tk.Canvas(frame, width=72, height=72, bg=BG, highlightthickness=0)
        check_canvas.create_oval(4, 4, 68, 68, fill=SURFACE, outline="")
        check_canvas.create_line(24, 37, 33, 46, 49, 28, fill=WHITE, width=3, capstyle="round", joinstyle="round")
        check_canvas.pack(pady=(58, 14))

        tk.Label(
            frame, text="Salvo", bg=BG, fg=WHITE, font=("Segoe UI", 22, "bold")
        ).pack(pady=(0, 6))

        self.saved_name_lbl = tk.Label(
            frame, text="", bg=BG, fg=TEXT, font=("Segoe UI", 9, "bold")
        )
        self.saved_name_lbl.pack()

        self.saved_size_lbl = tk.Label(
            frame, text="", bg=BG, fg=MUTED, font=("Segoe UI", 9)
        )
        self.saved_size_lbl.pack(pady=(2, 18))

        # Bloco compacto com o resumo de desempenho temporario
        self.saved_perf_box = tk.Frame(
            frame, bg=SURFACE, padx=12, pady=10,
            highlightbackground=BORDER, highlightthickness=1,
        )
        self.saved_perf_line1 = tk.Label(
            self.saved_perf_box, text="", bg=SURFACE, fg=TEXT, font=("Consolas", 8), anchor="w"
        )
        self.saved_perf_line1.pack(fill="x")
        self.saved_perf_line2 = tk.Label(
            self.saved_perf_box, text="", bg=SURFACE, fg=MUTED, font=("Consolas", 8), anchor="w"
        )
        self.saved_perf_line2.pack(fill="x", pady=(2, 8))

        perf_actions = tk.Frame(self.saved_perf_box, bg=SURFACE)
        perf_actions.pack(fill="x")
        self.copy_perf_btn = tk.Label(
            perf_actions, text="Copiar resumo", bg=SURFACE_HOVER, fg=TEXT,
            font=("Segoe UI", 8, "bold"), padx=10, pady=4, cursor="hand2",
        )
        self.copy_perf_btn.pack(side="left")
        self.copy_perf_btn.bind("<Button-1>", lambda e: self._copy_perf_report())

        self.open_csv_btn = tk.Label(
            perf_actions, text="Abrir CSV", bg=SURFACE_HOVER, fg=MUTED,
            font=("Segoe UI", 8), padx=10, pady=4, cursor="hand2",
        )
        self.open_csv_btn.pack(side="left", padx=(8, 0))
        self.open_csv_btn.bind("<Button-1>", lambda e: self._open_perf_csv())

        self.saved_perf_box.pack(fill="x", pady=(0, 20))

        self.open_editor_btn = tk.Label(
            frame, text="Abrir no ELETRO Editor",
            bg=WHITE, fg=BG, font=("Segoe UI", 10, "bold"),
            pady=12, cursor="hand2",
        )
        self.open_editor_btn.pack(fill="x", pady=(0, 12))
        self.open_editor_btn.bind("<Button-1>", lambda e: self._open_in_editor())
        self.open_editor_btn.bind("<Enter>", lambda e: self.open_editor_btn.configure(bg="#E2E8F0"))
        self.open_editor_btn.bind("<Leave>", lambda e: self.open_editor_btn.configure(bg=WHITE))

        self.record_again_btn = tk.Label(
            frame, text="Gravar de novo",
            bg=SURFACE, fg=WHITE, font=("Segoe UI", 10, "bold"),
            pady=12, cursor="hand2",
        )
        self.record_again_btn.pack(fill="x")
        self.record_again_btn.bind("<Button-1>", lambda e: self._back_to_ready())
        self.record_again_btn.bind("<Enter>", lambda e: self.record_again_btn.configure(bg=SURFACE_HOVER))
        self.record_again_btn.bind("<Leave>", lambda e: self.record_again_btn.configure(bg=SURFACE))

    def _show_view(self, name):
        for v in self.views.values():
            v.pack_forget()
        self.views[name].pack(fill="both", expand=True)

    def _refresh_preset_buttons(self):
        selected = self.preset_var.get()
        if hasattr(self, "seg_btns"):
            for name, lbl in self.seg_btns.items():
                try:
                    if lbl.winfo_exists():
                        if name == selected:
                            lbl.configure(bg=WHITE, fg=BG)
                        else:
                            lbl.configure(bg=SURFACE, fg=MUTED)
                except tk.TclError:
                    pass
        self._refresh_ready_meta()

    def _select_preset(self, name):
        self.preset_var.set(name)
        self._refresh_preset_buttons()
        self._save_config()

    def _refresh_folder_label(self):
        if not hasattr(self, "folder_label"):
            return
        try:
            if self.folder_label.winfo_exists():
                folder_name = os.path.basename(self.output_dir.get().rstrip("\\/")) or self.output_dir.get()
                self.folder_label.configure(text=f"Salvando em {folder_name}")
        except tk.TclError:
            pass

    def _copy_perf_report(self):
        if not self.last_perf_summary:
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.last_perf_summary["report_text"])
            self.copy_perf_btn.configure(text="Copiado!")
            self.root.after(1500, lambda: self.copy_perf_btn.configure(text="Copiar resumo"))
        except Exception:
            pass

    def _open_perf_csv(self):
        if not self.last_perf_summary:
            return
        csv_path = self.last_perf_summary.get("csv_path")
        if csv_path and os.path.isfile(csv_path):
            try:
                os.startfile(csv_path)
            except Exception:
                pass

    def _load_avatar_photo(self, filename):
        path = os.path.join(APP_DATA_DIR, filename)
        if not os.path.isfile(path):
            return None
        try:
            return tk.PhotoImage(file=path)
        except Exception:
            return None

    def _rebuild_profile_overlay(self):
        if not self.ffmpeg_bin:
            return
        name = self.profile_name_var.get().strip()[:24]
        size_key = self.profile_size_var.get()
        try:
            path = build_profile_overlay_png(self.ffmpeg_bin, name, APP_DATA_DIR, size_key)
            self._profile_overlay_path = path
            if path and os.path.isfile(path):
                self._overlay_preview_photo = tk.PhotoImage(file=path)
            else:
                self._overlay_preview_photo = None
        except Exception as exc:
            log_error(f"Erro ao gerar overlay do perfil: {exc}")
            self._profile_overlay_path = None
            self._overlay_preview_photo = None
        self._layout_preview_profile()

    def _draw_profile_pill_frame(self, width):
        if not hasattr(self, "header_profile_canvas"):
            return
        w = max(self._profile_min_w, int(round(width)))
        h = self._profile_h
        self._profile_cur_w = w
        self.header_profile_canvas.configure(width=w, height=h)

        # Cache de pilulas arredondadas anti-aliased por largura inteira (evita serrilhado)
        pill_photo = self._profile_pill_cache.get(w)
        if pill_photo is None:
            if len(self._profile_pill_cache) > 80:
                self._profile_pill_cache.clear()
            img = render_pill_image(w, h, bg_color=SURFACE, border_color=None, border_width=0)
            pill_photo = ImageTk.PhotoImage(img)
            self._profile_pill_cache[w] = pill_photo
        self._profile_pill_photo = pill_photo
        self.header_profile_canvas.itemconfigure(
            self._profile_bg_img_id, image=pill_photo, state="normal"
        )
        self.header_profile_canvas.tag_lower(self._profile_bg_img_id)

        # Avatar sempre centralizado a esquerda (recolhido fica exatamente no centro do circulo)
        cx = 17
        cy = h // 2
        if self._profile_has_avatar and self._avatar_sm_photo:
            self.header_profile_canvas.coords(self._profile_av_img_id, cx, cy)
            self.header_profile_canvas.itemconfigure(
                self._profile_av_img_id, image=self._avatar_sm_photo, state="normal"
            )
            self.header_profile_canvas.itemconfigure(self._profile_av_txt_id, state="hidden")
            self.header_profile_canvas.itemconfigure(self._profile_av_circle_id, state="hidden")
        else:
            self.header_profile_canvas.coords(self._profile_av_circle_id, cx - 12, cy - 12, cx + 12, cy + 12)
            self.header_profile_canvas.coords(self._profile_av_txt_id, cx, cy)
            self.header_profile_canvas.itemconfigure(self._profile_av_img_id, state="hidden")
            self.header_profile_canvas.itemconfigure(self._profile_av_circle_id, state="normal")
            self.header_profile_canvas.itemconfigure(
                self._profile_av_txt_id, text=self._profile_initials, state="normal"
            )

        # Mostra/oculta o texto conforme espaco disponivel durante a animacao
        avail = w - 42
        if avail > 12 and self._profile_text_full:
            self.header_profile_canvas.coords(self._profile_text_id, 35, cy)
            self.header_profile_canvas.itemconfigure(
                self._profile_text_id, text=self._profile_text_full, state="normal"
            )
        else:
            self.header_profile_canvas.itemconfigure(self._profile_text_id, state="hidden")

    def _animate_profile_width(self, target_w, duration_ms=260):
        if self._profile_anim_job:
            try:
                self.root.after_cancel(self._profile_anim_job)
            except Exception:
                pass
            self._profile_anim_job = None
        start_w = float(self._profile_cur_w)
        delta = float(target_w) - start_w
        if abs(delta) < 1.0:
            self._draw_profile_pill_frame(target_w)
            return
        steps = 12
        interval = max(14, int(duration_ms / steps))
        state = {"i": 0}

        def _step():
            state["i"] += 1
            t = min(1.0, state["i"] / float(steps))
            # Ease-out cubic
            eased = 1.0 - (1.0 - t) ** 3
            cur = start_w + delta * eased
            self._draw_profile_pill_frame(cur)
            if state["i"] < steps:
                try:
                    self._profile_anim_job = self.root.after(interval, _step)
                except tk.TclError:
                    self._profile_anim_job = None
            else:
                self._profile_anim_job = None

        _step()

    def _cancel_profile_collapse(self):
        if self._profile_collapse_job:
            try:
                self.root.after_cancel(self._profile_collapse_job)
            except Exception:
                pass
            self._profile_collapse_job = None

    def _schedule_profile_collapse(self, delay_ms=3000):
        self._cancel_profile_collapse()
        if not self._profile_text_full:
            return
        try:
            self._profile_collapse_job = self.root.after(delay_ms, self._collapse_profile_chip)
        except tk.TclError:
            pass

    def _collapse_profile_chip(self):
        self._profile_collapse_job = None
        self._profile_expanded = False
        self._animate_profile_width(self._profile_min_w, duration_ms=280)

    def _on_profile_hover(self, entering):
        if not self._profile_text_full:
            return
        if entering:
            self._cancel_profile_collapse()
            if not self._profile_expanded:
                self._profile_expanded = True
                self._animate_profile_width(self._profile_full_w, duration_ms=220)
        else:
            self._schedule_profile_collapse(delay_ms=1200)

    def _measure_profile_greeting_width(self, text):
        if not text:
            return self._profile_min_w
        try:
            import tkinter.font as tkfont
            f = tkfont.Font(family="Segoe UI", size=9, weight="bold")
            tw = f.measure(text)
            return max(self._profile_min_w, 36 + tw + 14)
        except Exception:
            return max(self._profile_min_w, 36 + len(text) * 7 + 14)

    def _refresh_profile_ui(self, editor_canvas=None, schedule_collapse=False):
        raw_name = self.profile_name_var.get().strip()[:24]
        short_name = first_word_name(raw_name)
        initials = profile_initials(raw_name)
        greeting = f"Olá, {short_name}" if short_name else ""
        has_avatar = os.path.isfile(os.path.join(APP_DATA_DIR, AVATAR_FILENAME_SM))
        show = bool(self.show_profile_var.get()) and bool(short_name or has_avatar)

        sm_photo = self._load_avatar_photo(AVATAR_FILENAME_SM)
        self._avatar_sm_photo = sm_photo
        self._profile_has_avatar = bool(sm_photo)
        self._profile_initials = initials
        self._profile_text_full = greeting
        self._profile_full_w = self._measure_profile_greeting_width(greeting)

        if hasattr(self, "header_profile_canvas"):
            if show:
                if not self.header_profile_canvas.winfo_manager():
                    self.header_profile_canvas.pack(side="left")
                if schedule_collapse and greeting:
                    self._profile_expanded = True
                    self._draw_profile_pill_frame(self._profile_full_w)
                    self._schedule_profile_collapse(3000)
                else:
                    target = self._profile_full_w if (self._profile_expanded and greeting) else self._profile_min_w
                    self._draw_profile_pill_frame(target)
            else:
                self._cancel_profile_collapse()
                self.header_profile_canvas.pack_forget()

        if editor_canvas and editor_canvas.winfo_exists():
            lg_photo = self._load_avatar_photo(AVATAR_FILENAME_LG)
            self._avatar_lg_photo = lg_photo
            editor_canvas.delete("all")
            if lg_photo:
                editor_canvas.create_image(32, 32, image=lg_photo, anchor="center")
            else:
                editor_canvas.create_oval(1, 1, 63, 63, fill=SURFACE_HOVER, outline=BORDER, width=1)
                editor_canvas.create_text(32, 32, text=initials if raw_name else "+", fill=MUTED, font=("Segoe UI", 16, "bold"))

    def _open_settings(self):
        if hasattr(self, "help_tooltip"):
            self.help_tooltip.hide()
        if self.settings_win and self.settings_win.winfo_exists():
            self.settings_win.focus()
            return
        win = tk.Toplevel(self.root)
        win.title("Ajustes")
        win.configure(bg=BG)
        win.geometry("360x705")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()
        self._apply_icon(win)
        apply_dark_titlebar(win)
        self.settings_win = win

        body = tk.Frame(win, bg=BG, padx=20, pady=16)
        body.pack(fill="both", expand=True)

        # Bloco fixo de Perfil (foto circular 64x64 + nome)
        profile_box = tk.Frame(
            body, bg=SURFACE, height=192, padx=12, pady=10,
            highlightbackground=BORDER, highlightthickness=1,
        )
        profile_box.pack(fill="x", pady=(0, 14))
        profile_box.pack_propagate(False)

        prof_top = tk.Frame(profile_box, bg=SURFACE, height=66)
        prof_top.pack(fill="x")
        prof_top.pack_propagate(False)

        editor_avatar = tk.Canvas(prof_top, width=64, height=64, bg=SURFACE, highlightthickness=0)
        editor_avatar.pack(side="left", padx=(0, 12))

        prof_fields = tk.Frame(prof_top, bg=SURFACE)
        prof_fields.pack(side="left", fill="both", expand=True)
        tk.Label(
            prof_fields, text="Quem está gravando", bg=SURFACE, fg=MUTED,
            font=("Segoe UI", 8), anchor="w",
        ).pack(fill="x")
        name_entry = tk.Entry(
            prof_fields, textvariable=self.profile_name_var, bg=BG, fg=TEXT,
            relief="flat", insertbackground=WHITE, font=("Segoe UI", 9),
        )
        name_entry.pack(fill="x", ipady=3, pady=(2, 6))
        name_entry.bind("<KeyRelease>", lambda e: self._refresh_profile_ui(editor_avatar))

        prof_btns = tk.Frame(prof_fields, bg=SURFACE)
        prof_btns.pack(fill="x")

        def pick_photo():
            if not self.ffmpeg_bin:
                messagebox.showerror("FFmpeg não encontrado", "Não foi possível processar a foto.", parent=win)
                return
            chosen = filedialog.askopenfilename(
                parent=win,
                title="Escolher foto do perfil",
                filetypes=[("Imagens", "*.png *.jpg *.jpeg *.webp *.bmp")],
            )
            if not chosen:
                return
            try:
                build_profile_avatars(self.ffmpeg_bin, chosen, APP_DATA_DIR)
                self._rebuild_profile_overlay()
                self._refresh_profile_ui(editor_avatar)
                self._save_config()
            except Exception as exc:
                messagebox.showerror("Erro na foto", str(exc), parent=win)

        def remove_photo():
            clear_profile_avatars(APP_DATA_DIR)
            self._rebuild_profile_overlay()
            self._refresh_profile_ui(editor_avatar)
            self._save_config()

        tk.Button(
            prof_btns, text="Escolher foto", command=pick_photo,
            bg=SURFACE_HOVER, fg=TEXT, relief="flat", padx=8, pady=2,
            font=("Segoe UI", 8, "bold"), cursor="hand2",
        ).pack(side="left")
        tk.Button(
            prof_btns, text="Remover", command=remove_photo,
            bg=SURFACE, fg=MUTED, relief="flat", padx=8, pady=2,
            font=("Segoe UI", 8), cursor="hand2",
        ).pack(side="left", padx=(6, 0))

        prof_toggle_row = tk.Frame(profile_box, bg=SURFACE)
        prof_toggle_row.pack(fill="x", pady=(8, 4))
        tk.Label(
            prof_toggle_row, text="Exibir perfil na header", bg=SURFACE, fg=MUTED,
            font=("Segoe UI", 8),
        ).pack(side="left")
        ToggleSwitch(
            prof_toggle_row, self.show_profile_var,
            command=lambda: (self._refresh_profile_ui(editor_avatar), self._save_config()),
        ).pack(side="right")

        prof_vid_row = tk.Frame(profile_box, bg=SURFACE)
        prof_vid_row.pack(fill="x", pady=(0, 6))
        tk.Label(
            prof_vid_row, text="Gravar perfil no vídeo", bg=SURFACE, fg=MUTED,
            font=("Segoe UI", 8),
        ).pack(side="left")
        ToggleSwitch(
            prof_vid_row, self.show_profile_in_video_var,
            command=lambda: (self._layout_preview_profile(), self._save_config()),
        ).pack(side="right")

        def _capture_options():
            wins = [f"Janela: {t}" for t in list_open_windows()]
            return [*self.mon_opts, *wins]

        prof_pos_row = tk.Frame(profile_box, bg=SURFACE)
        prof_pos_row.pack(fill="x")
        DarkDropdown(
            prof_pos_row, self.profile_pos_var, list(OVERLAY_POSITIONS),
            on_change=lambda _v: (self._layout_preview_profile(), self._save_config()),
            bg=BG,
        ).pack(side="left", fill="x", expand=True)
        size_dd = DarkDropdown(
            prof_pos_row, self.profile_size_var, list(OVERLAY_SIZES.keys()),
            on_change=lambda _v: (self._rebuild_profile_overlay(), self._save_config()),
            bg=BG,
        )
        size_dd.configure(width=96)
        size_dd.pack_propagate(False)
        size_dd.pack(side="left", padx=(6, 0), fill="y")

        self._refresh_profile_ui(editor_avatar)

        tk.Label(body, text="Qualidade de vídeo", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")
        seg_box = tk.Frame(body, bg=SURFACE, padx=3, pady=3)
        seg_box.pack(fill="x", pady=(4, 12))
        self.seg_btns = {}
        for name in PRESETS.keys():
            lbl = tk.Label(
                seg_box, text=name, font=("Segoe UI", 9, "bold"),
                pady=6, cursor="hand2",
            )
            lbl.pack(side="left", fill="x", expand=True)
            lbl.bind("<Button-1>", lambda e, n=name: self._select_preset(n))
            self.seg_btns[name] = lbl
        self._refresh_preset_buttons()

        enh_row = tk.Frame(body, bg=BG)
        enh_row.pack(fill="x", pady=(0, 12))
        tk.Label(enh_row, text="Melhorar voz", bg=BG, fg=TEXT, font=("Segoe UI", 9, "bold")).pack(side="left")
        ToggleSwitch(
            enh_row,
            self.mic_enhance_var,
            command=lambda: (self._refresh_ready_meta(), self._save_config()),
        ).pack(side="right")

        tk.Label(body, text="Tela / Janela", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")
        DarkDropdown(
            body, self.monitor_var, _capture_options(),
            on_change=lambda _v: self._save_config(),
            values_provider=_capture_options,
            bg=SURFACE,
        ).pack(fill="x", pady=(4, 12))

        tk.Label(body, text="Salvar em", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")
        dir_row = tk.Frame(body, bg=BG)
        dir_row.pack(fill="x", pady=(3, 12))
        tk.Entry(
            dir_row, textvariable=self.output_dir, bg=SURFACE, fg=TEXT,
            relief="flat", insertbackground=WHITE, font=("Segoe UI", 9),
        ).pack(side="left", fill="x", expand=True, ipady=4)

        def pick():
            chosen = filedialog.askdirectory(initialdir=self.output_dir.get(), parent=win)
            if chosen:
                self.output_dir.set(chosen)
                self._refresh_folder_label()
                self._save_config()

        tk.Button(
            dir_row, text="...", command=pick, bg=SURFACE_HOVER, fg=TEXT,
            relief="flat", padx=10, cursor="hand2",
        ).pack(side="left", padx=(6, 0))

        gain_row = tk.Frame(body, bg=BG)
        gain_row.pack(fill="x")
        tk.Label(gain_row, text="Ganho extra do mic", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        gain_lbl = tk.Label(
            gain_row, text=f"+{self.mic_gain_var.get():.0f} dB",
            bg=BG, fg=WHITE, font=("Consolas", 9, "bold"),
        )
        gain_lbl.pack(side="right")

        def on_gain(val):
            gain_lbl.configure(text=f"+{float(val):.0f} dB")

        DarkSlider(
            body, self.mic_gain_var, from_=0.0, to=24.0, on_change=on_gain,
        ).pack(fill="x", pady=(4, 12))

        badge_row = tk.Frame(body, bg=BG)
        badge_row.pack(fill="x", pady=(0, 6))
        tk.Label(
            badge_row, text="Contador de tempo flutuante", bg=BG, fg=TEXT,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left")
        ToggleSwitch(
            badge_row, self.show_badge_var, command=self._save_config,
        ).pack(side="right")

        badge_pos_row = tk.Frame(body, bg=BG)
        badge_pos_row.pack(fill="x", pady=(0, 10))
        tk.Label(badge_pos_row, text="Posição do contador", bg=BG, fg=MUTED, font=("Segoe UI", 8)).pack(side="left")
        bpos_dd = DarkDropdown(
            badge_pos_row, self.badge_pos_var, list(OVERLAY_POSITIONS),
            on_change=lambda _v: self._save_config(),
            bg=SURFACE,
        )
        bpos_dd.configure(width=164)
        bpos_dd.pack_propagate(False)
        bpos_dd.pack(side="right")

        perf_row = tk.Frame(body, bg=BG)
        perf_row.pack(fill="x", pady=(6, 14))
        perf_txt = tk.Frame(perf_row, bg=BG)
        perf_txt.pack(side="left", fill="x", expand=True)
        tk.Label(
            perf_txt, text="Monitorar desempenho", bg=BG, fg=TEXT,
            font=("Segoe UI", 9, "bold"), anchor="w",
        ).pack(fill="x")
        tk.Label(
            perf_txt, text="Gera CSV e resumo ao finalizar", bg=BG, fg=MUTED,
            font=("Segoe UI", 8), anchor="w",
        ).pack(fill="x")

        def on_perf_toggle():
            if not self.perf_monitor_var.get():
                self._baseline_samples.clear()
                self.rec_live_perf_lbl.configure(text="")
            self._save_config()

        ToggleSwitch(perf_row, self.perf_monitor_var, command=on_perf_toggle).pack(side="right")

        def close_and_save():
            self._rebuild_profile_overlay()
            self._refresh_folder_label()
            self._refresh_ready_meta()
            self._refresh_profile_ui(schedule_collapse=True)
            self._sync_dock_ui()
            self._save_config()
            win.destroy()

        tk.Label(
            body, text=f"Gravador Leve • v{APP_VERSION}", bg=BG, fg=MUTED,
            font=("Segoe UI", 8),
        ).pack(side="bottom", pady=(8, 0))

        tk.Button(
            body, text="Salvar ajustes", command=close_and_save,
            bg=WHITE, fg=BG, relief="flat", pady=8,
            font=("Segoe UI", 9, "bold"), cursor="hand2",
        ).pack(side="bottom", fill="x", pady=(12, 0))

    def _trigger_update(self, parent_win, status_lbl, upd_btn):
        if self._update_busy:
            return
        if self.session:
            messagebox.showwarning(
                "Gravação em andamento",
                "Finalize a gravação antes de atualizar o aplicativo.",
                parent=parent_win,
            )
            return

        manifest_url = self.update_url_var.get().strip()
        self._save_config()

        if not manifest_url:
            chosen = filedialog.askopenfilename(
                parent=parent_win,
                title="Selecionar instalador de atualização",
                filetypes=[("Instalador Windows", "*.exe")],
            )
            if not chosen:
                status_lbl.configure(text="Defina uma URL ou escolha um .exe local.", fg=MUTED)
                return
            self._apply_installer_update(parent_win, status_lbl, chosen, silent=False)
            return

        self._update_busy = True
        upd_btn.configure(state="disabled", text="Verificando...")
        status_lbl.configure(text="Consultando servidor de atualização...", fg=MUTED)

        def set_ui(fn):
            self._ui_queue.put(fn)

        def _safe_run(fn):
            try:
                if parent_win.winfo_exists():
                    fn()
            except tk.TclError:
                pass

        def worker():
            try:
                info = fetch_update_manifest(manifest_url)
                if not is_newer_version(info.version, APP_VERSION):
                    def on_latest():
                        self._update_busy = False
                        upd_btn.configure(state="normal", text="Atualizar")
                        status_lbl.configure(text=f"Você já está na versão atual (v{APP_VERSION}).", fg=TEXT)
                    set_ui(lambda: _safe_run(on_latest))
                    return

                def on_found():
                    notes = f"\n\nNovidades:\n{info.notes}" if info.notes else ""
                    confirm = messagebox.askyesno(
                        "Atualização disponível",
                        f"Nova versão encontrada: v{info.version}\n"
                        f"Versão instalada: v{APP_VERSION}{notes}\n\n"
                        "Deseja baixar e instalar agora?",
                        parent=parent_win,
                    )
                    if not confirm:
                        self._update_busy = False
                        upd_btn.configure(state="normal", text="Atualizar")
                        status_lbl.configure(text="Atualização cancelada.", fg=MUTED)
                        return
                    upd_btn.configure(text="Baixando...")
                    status_lbl.configure(text=f"Baixando v{info.version}...", fg=TEXT)
                    threading.Thread(target=download_worker, args=(info,), daemon=True).start()

                set_ui(lambda: _safe_run(on_found))
            except Exception as exc:
                err_msg = str(exc) or "Erro inesperado ao consultar atualização."
                def on_err(m=err_msg):
                    self._update_busy = False
                    upd_btn.configure(state="normal", text="Atualizar")
                    status_lbl.configure(text=m, fg="#ff8f8f")
                set_ui(lambda: _safe_run(on_err))

        def download_worker(info):
            def on_prog(pct):
                set_ui(lambda p=pct: _safe_run(lambda: status_lbl.configure(text=f"Baixando v{info.version}... {p:.0f}%", fg=TEXT)))

            try:
                installer_path = download_installer(info, on_progress=on_prog)
                set_ui(lambda: _safe_run(lambda: self._apply_installer_update(parent_win, status_lbl, installer_path, silent=True)))
            except Exception as exc:
                err_msg = str(exc) or "Erro inesperado ao baixar atualização."
                def on_dl_err(m=err_msg):
                    self._update_busy = False
                    upd_btn.configure(state="normal", text="Atualizar")
                    status_lbl.configure(text=m, fg="#ff8f8f")
                set_ui(lambda: _safe_run(on_dl_err))

        threading.Thread(target=worker, daemon=True).start()

    def _check_update_in_background(self):
        # Agenda a proxima verificacao periodica para detectar novas versoes mesmo com o app aberto
        try:
            self.root.after(UPDATE_POLL_INTERVAL_MS, self._check_update_in_background)
        except tk.TclError:
            return

        manifest_url = (self.update_url_var.get() or DEFAULT_UPDATE_MANIFEST_URL).strip()
        if not manifest_url or self._update_busy or self.session:
            return

        def worker():
            try:
                info = fetch_update_manifest(manifest_url)
                if is_newer_version(info.version, APP_VERSION):
                    self._ui_queue.put(lambda i=info: self._show_update_banner(i))
            except Exception as exc:
                log_error(f"Falha na checagem automatica de update: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _show_update_banner(self, info):
        self._pending_update = info
        if not hasattr(self, "update_pill") or self._update_busy:
            return
        self._recolor_pill(self.update_pill, ACCENT)
        self.update_pill.itemconfigure(self.update_spinner_id, state="hidden")
        self.update_pill.coords(self.update_pill_text, 91, 15)
        self.update_pill.itemconfig(self.update_pill_text, text="Atualização disponível", fill=WHITE)
        self.update_pill.configure(cursor="hand2")
        if not self.update_pill.winfo_manager():
            # Em pack(side="right"), omitir before= coloca a pilula imediatamente a ESQUERDA da engrenagem
            self.update_pill.pack(side="right", padx=(0, 12))

    def _tick_update_spinner(self):
        if not self._update_busy or not hasattr(self, "update_pill"):
            self._update_spinner_job = None
            return
        angle = (self._update_spinner_idx * -30) % 360
        self._update_spinner_idx += 1
        self.update_pill.itemconfigure(self.update_spinner_id, start=angle, state="normal")
        self.update_pill.coords(self.update_pill_text, 102, 15)
        if self._update_progress_pct is not None:
            txt = f"Atualizando... {self._update_progress_pct:.0f}%"
        else:
            txt = "Atualizando..."
        self.update_pill.itemconfig(self.update_pill_text, text=txt, fill=TEXT)
        self._update_spinner_job = self.root.after(60, self._tick_update_spinner)

    def _stop_update_spinner(self):
        if self._update_spinner_job:
            try:
                self.root.after_cancel(self._update_spinner_job)
            except Exception:
                pass
            self._update_spinner_job = None
        if hasattr(self, "update_pill") and hasattr(self, "update_spinner_id"):
            self.update_pill.itemconfigure(self.update_spinner_id, state="hidden")
            self.update_pill.coords(self.update_pill_text, 91, 15)

    def _on_banner_update_click(self):
        info = self._pending_update
        if not info or self._update_busy:
            return
        if self.session:
            messagebox.showwarning(
                "Gravação em andamento",
                "Finalize a gravação antes de atualizar o aplicativo.",
                parent=self.root,
            )
            return

        # Sem popup de confirmacao: inicia o download diretamente em estado cinza + spinner
        self._update_busy = True
        self._update_progress_pct = 0.0
        self._update_spinner_idx = 0
        self._recolor_pill(self.update_pill, "#2A2A32")
        self.update_pill.configure(cursor="arrow")
        self._tick_update_spinner()

        def download_worker():
            def on_prog(pct):
                self._ui_queue.put(lambda p=pct: setattr(self, "_update_progress_pct", p))

            try:
                installer_path = download_installer(info, on_progress=on_prog)
                self._ui_queue.put(lambda: self._apply_banner_update(installer_path))
            except Exception as exc:
                self._ui_queue.put(lambda e=exc: self._on_banner_update_error(e, info))

        threading.Thread(target=download_worker, daemon=True).start()

    def _apply_banner_update(self, installer_path):
        try:
            launch_installer(installer_path, silent=True)
            self._stop_update_spinner()
            self.update_pill.itemconfig(self.update_pill_text, text="Instalando...", fill=TEXT)
            self._update_busy = False
            self.root.after(250, self._on_close)
        except Exception as exc:
            self._stop_update_spinner()
            self._update_busy = False
            self._recolor_pill(self.update_pill, ACCENT)
            self.update_pill.configure(cursor="hand2")
            self.update_pill.itemconfig(self.update_pill_text, text="Tentar novamente", fill=WHITE)
            messagebox.showerror("Erro ao atualizar", str(exc), parent=self.root)

    def _on_banner_update_error(self, exc, info):
        self._stop_update_spinner()
        self._update_busy = False
        self._recolor_pill(self.update_pill, ACCENT)
        self.update_pill.configure(cursor="hand2")
        self.update_pill.itemconfig(self.update_pill_text, text="Atualização disponível", fill=WHITE)
        messagebox.showerror("Erro ao baixar atualização", str(exc), parent=self.root)

    def _apply_installer_update(self, parent_win, status_lbl, installer_path, silent=False):
        try:
            launch_installer(installer_path, silent=silent)
            status_lbl.configure(text="Instalador iniciado. Encerrando aplicativo...", fg=TEXT)
            self._update_busy = False
            self.root.after(400, self._on_close)
        except UpdateError as exc:
            self._update_busy = False
            status_lbl.configure(text=str(exc), fg="#ff8f8f")
            messagebox.showerror("Erro ao atualizar", str(exc), parent=parent_win)

    def _start_preview_monitor(self):
        if self.session or self.preview_pa:
            return
        try:
            self.preview_pa = pyaudio.PyAudio()
            mic_dev, sys_dev = get_wasapi_devices(self.preview_pa)
            if mic_dev:
                m = AudioLevelMonitor(self.preview_pa, mic_dev)
                if m.start():
                    self.preview_mic = m
            if sys_dev:
                s = AudioLevelMonitor(self.preview_pa, sys_dev)
                if s.start():
                    self.preview_sys = s
        except Exception:
            self._stop_preview_monitor()

    def _stop_preview_monitor(self):
        if self.preview_mic:
            self.preview_mic.stop()
            self.preview_mic = None
        if self.preview_sys:
            self.preview_sys.stop()
            self.preview_sys = None
        if self.preview_pa:
            try:
                self.preview_pa.terminate()
            except Exception:
                pass
            self.preview_pa = None

    def _on_start_click(self):
        if self.busy or not self.ffmpeg_bin:
            return
        out_dir_check = self.output_dir.get().strip() or os.path.expanduser("~")
        ok_out, free_out_mb = check_free_disk_mb(out_dir_check, min_mb=500)
        ok_tmp, free_tmp_mb = check_free_disk_mb(tempfile.gettempdir(), min_mb=500)
        if not ok_out or not ok_tmp:
            worst = min(v for v in (free_out_mb, free_tmp_mb) if v >= 0)
            messagebox.showwarning(
                "Espaço insuficiente em disco",
                f"Há apenas {worst:.0f} MB livres.\n\n"
                "Libere pelo menos 500 MB antes de gravar para evitar vídeos corrompidos ou sem áudio.",
                parent=self.root,
            )
            return
        if hasattr(self, "help_tooltip"):
            self.help_tooltip.hide()
        self._save_config()
        self._stop_preview_monitor()
        self._preview_photo = None
        self.busy = True
        self._last_rec_sec = -1
        self._last_rec_live_text = ""
        self._show_view("recording")
        self.rec_status_lbl.configure(text="Preparando...")
        self.rec_timer.configure(text="00:00")
        self.rec_live_perf_lbl.configure(text="")
        self.rec_mic_bar.set_paused(True)
        self.rec_sys_bar.set_paused(True)

        mon_idx = self._selected_monitor_idx()
        preset_name = self.preset_var.get()
        preset = PRESETS[preset_name]
        out_dir = self.output_dir.get().strip()
        mic_gain = float(self.mic_gain_var.get())
        mic_enhance = bool(self.mic_enhance_var.get())
        use_perf = bool(self.perf_monitor_var.get())
        baseline_copy = list(self._baseline_samples) if use_perf else []

        overlay_path = None
        if self.show_profile_in_video_var.get():
            if not self._profile_overlay_path or not os.path.isfile(self._profile_overlay_path):
                self._rebuild_profile_overlay()
            overlay_path = self._profile_overlay_path
        profile_pos = self.profile_pos_var.get()

        selected_target = self.monitor_var.get().strip()
        win_title = selected_target[len("Janela: "):].strip() if selected_target.startswith("Janela: ") else None
        capture_mic = not bool(self.mic_muted_var.get())
        capture_sys = not bool(self.sys_muted_var.get())
        src_scale = float(self._source_scale)
        src_ox = float(self._source_ox)
        src_oy = float(self._source_oy)

        def worker():
            sess = None
            try:
                sess = RecordingSession(
                    self.ffmpeg_bin, mon_idx, preset_name, preset, out_dir,
                    mic_gain_db=mic_gain,
                    mic_enhance=mic_enhance,
                    perf_sampler=(self.sampler or WinMetricsSampler()) if use_perf else None,
                    baseline_rows=baseline_copy,
                    profile_overlay_path=overlay_path,
                    profile_pos=profile_pos,
                    window_title=win_title,
                    capture_mic=capture_mic,
                    capture_sys=capture_sys,
                    source_scale=src_scale,
                    source_ox=src_ox,
                    source_oy=src_oy,
                )
                summary = sess.prepare()
                sess.start_segment()
                self.root.after(0, lambda s=sess, sm=summary: self._on_started(s, sm))
            except Exception as exc:
                if sess:
                    sess.abort()
                msg = str(exc)
                self.root.after(0, lambda m=msg: self._on_start_error(m))

        threading.Thread(target=worker, daemon=True).start()

    def _on_started(self, sess, summary):
        self.session = sess
        self.busy = False
        self.rec_status_lbl.configure(text="Gravando")
        self.rec_dot.itemconfig(self.rec_dot_id, fill=ACCENT)
        self.rec_hint.configure(text=f"{summary}  •  Ctrl+Shift+P pausa")
        if self.show_badge_var.get():
            self.badge = PauseBadge(self.root, self._toggle_pause, position=self.badge_pos_var.get())

    def _on_start_error(self, msg):
        self.busy = False
        self._show_view("ready")
        self._start_preview_monitor()
        messagebox.showerror("Erro ao iniciar", msg)

    def _toggle_pause(self):
        if self.busy or not self.session or not self.session.is_recording:
            return
        self.busy = True
        pausing = not self.session.is_paused
        status_txt = "Pausando..." if pausing else "Retomando..."
        self.rec_status_lbl.configure(text=status_txt)
        if self.badge:
            self.badge.set_status(status_txt)

        def worker():
            try:
                if pausing:
                    self.session.stop_segment()
                else:
                    self.session.start_segment()
                self.root.after(0, lambda p=pausing: self._on_pause_done(p))
            except Exception as exc:
                msg = str(exc)
                self.root.after(0, lambda m=msg: self._on_pause_error(m))

        threading.Thread(target=worker, daemon=True).start()

    def _on_pause_done(self, paused):
        self.busy = False
        if paused:
            self.rec_status_lbl.configure(text="Pausado")
            self.rec_dot.itemconfig(self.rec_dot_id, fill=BADGE_MUTED)
        else:
            self.rec_status_lbl.configure(text="Gravando")
            self.rec_dot.itemconfig(self.rec_dot_id, fill=ACCENT)
        if self.badge:
            self.badge.update_state(self.session.current_elapsed() if self.session else 0, paused)

    def _on_pause_error(self, msg):
        self.busy = False
        if self.session and self.session.is_paused:
            self.rec_status_lbl.configure(text="Pausado")
            self.rec_dot.itemconfig(self.rec_dot_id, fill=BADGE_MUTED)
        elif self.session and self.session.is_recording:
            self.rec_status_lbl.configure(text="Gravando")
            self.rec_dot.itemconfig(self.rec_dot_id, fill=ACCENT)
        if self.badge:
            try:
                self.badge.update_state(
                    self.session.current_elapsed() if self.session else 0,
                    bool(self.session and self.session.is_paused),
                )
                self.badge.attributes("-topmost", False)
            except Exception:
                pass
        messagebox.showerror("Erro ao pausar/retomar", f"{msg}\n\nDetalhes salvos em gravador_erro.log")
        if self.badge:
            try:
                self.badge.attributes("-topmost", True)
            except Exception:
                pass

    def _on_stop_click(self):
        if self.busy or not self.session:
            return
        self._stop_and_save()

    def _stop_and_save(self, close_after=False):
        self.busy = True
        self.rec_status_lbl.configure(text="Salvando vídeo...")
        if self.badge:
            self.badge.destroy()
            self.badge = None

        sess = self.session

        def worker():
            try:
                final_path, perf_summary = sess.finalize()
                self.root.after(0, lambda: self._on_saved(final_path, perf_summary, close_after))
            except Exception as exc:
                msg = str(exc)
                self.root.after(0, lambda: self._on_save_error(msg, close_after))

        threading.Thread(target=worker, daemon=True).start()

    def _on_saved(self, final_path, perf_summary, close_after):
        self.session = None
        self.busy = False
        self.last_saved_path = final_path
        self.last_perf_summary = perf_summary
        size_mb = os.path.getsize(final_path) / (1024 * 1024)
        self.saved_name_lbl.configure(text=os.path.basename(final_path))
        self.saved_size_lbl.configure(text=f"{size_mb:.1f} MB".replace(".", ","))

        if perf_summary:
            self.saved_perf_line1.configure(text=perf_summary["line1"])
            self.saved_perf_line2.configure(text=perf_summary["line2"])
            if not self.saved_perf_box.winfo_manager():
                self.saved_perf_box.pack(fill="x", pady=(0, 20), before=self.open_editor_btn)
        else:
            self.saved_perf_box.pack_forget()

        if self.editor_path:
            self.open_editor_btn.configure(text="Abrir no ELETRO Editor", bg=WHITE, fg=BG)
        else:
            self.open_editor_btn.configure(text="Abrir pasta do vídeo", bg=WHITE, fg=BG)

        self._show_view("saved")
        if close_after:
            self._shutdown()

    def _on_save_error(self, msg, close_after):
        self.session = None
        self.busy = False
        self._show_view("ready")
        self._start_preview_monitor()
        messagebox.showerror("Erro ao finalizar", msg)
        if close_after:
            self._shutdown()

    def _open_in_editor(self):
        if not self.last_saved_path:
            return
        if self.editor_path:
            try:
                subprocess.Popen(
                    [self.editor_path, self.last_saved_path],
                    cwd=os.path.dirname(self.editor_path) or BASE_DIR,
                )
            except Exception:
                pass
        else:
            try:
                os.startfile(os.path.dirname(self.last_saved_path))
            except Exception:
                pass

    def _back_to_ready(self):
        self._baseline_samples.clear()
        self._show_view("ready")
        self._start_preview_monitor()

    def _toggle_record_hotkey(self):
        if self.busy:
            return
        if self.session and self.session.is_recording:
            self._on_stop_click()
        else:
            self._on_start_click()

    def _start_hotkey_listener(self):
        def loop():
            self.hotkey_tid = ctypes.windll.kernel32.GetCurrentThreadId()
            reg_pause = user32.RegisterHotKey(
                None, HOTKEY_PAUSE_ID, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_P
            )
            reg_rec = user32.RegisterHotKey(
                None, HOTKEY_RECORD_ID, MOD_NOREPEAT, VK_F9
            )
            if not reg_pause and not reg_rec:
                return
            msg = wintypes.MSG()
            try:
                while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    if msg.message == WM_HOTKEY:
                        if msg.wParam == HOTKEY_PAUSE_ID:
                            self._ui_queue.put(self._toggle_pause)
                        elif msg.wParam == HOTKEY_RECORD_ID:
                            self._ui_queue.put(self._toggle_record_hotkey)
            finally:
                if reg_pause:
                    user32.UnregisterHotKey(None, HOTKEY_PAUSE_ID)
                if reg_rec:
                    user32.UnregisterHotKey(None, HOTKEY_RECORD_ID)

        threading.Thread(target=loop, daemon=True).start()

    def _tick(self):
        # Drena callbacks de threads secundarias sempre na thread principal do Tkinter
        while True:
            try:
                fn = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception as exc:
                log_error(f"Erro em callback de UI: {exc}")

        if self.session and self.session.is_recording:
            elapsed = self.session.current_elapsed()
            sec = int(max(0, elapsed))
            if sec != self._last_rec_sec:
                self._last_rec_sec = sec
                self.rec_timer.configure(text=format_time(sec))
            if self.badge and not self.busy:
                self.badge.update_state(elapsed, self.session.is_paused)
            if not self._is_minimized_win():
                live_txt = self.session.live_perf_text() if self.perf_monitor_var.get() else ""
                if live_txt != self._last_rec_live_text:
                    self._last_rec_live_text = live_txt
                    self.rec_live_perf_lbl.configure(text=live_txt)
            self.root.after(250, self._tick)
            return

        if self.views["ready"].winfo_ismapped() and not self._is_minimized_win():
            gain = float(self.mic_gain_var.get())
            mic_muted = bool(self.mic_muted_var.get())
            sys_muted = bool(self.sys_muted_var.get())
            mic_db = DB_MIN if mic_muted else (self.preview_mic.level_db if self.preview_mic else DB_MIN)
            sys_db = DB_MIN if sys_muted else (self.preview_sys.level_db if self.preview_sys else DB_MIN)
            mic_display_db = DB_MIN if mic_db <= DB_MIN + 0.5 else min(DB_MAX, mic_db + gain)
            if hasattr(self, "dock_mic_bar"):
                self.dock_mic_bar.set_db(mic_display_db)
            if hasattr(self, "dock_sys_bar"):
                self.dock_sys_bar.set_db(sys_db)

            # Amostra de linha de base (apenas em memoria, a cada 2s)
            if self.perf_monitor_var.get() and self.sampler:
                now = time.perf_counter()
                if (now - self._last_baseline_ts) >= PERF_INTERVAL_SEC:
                    self._last_baseline_ts = now
                    m = self.sampler.sample(ff_pid=None)
                    m["timestamp"] = datetime.now().strftime("%H:%M:%S")
                    self._baseline_samples.append(m)

            self.root.after(60, self._tick)
            return

        self.root.after(300, self._tick)

    def _force_cleanup(self):
        self._preview_thread_stop.set()
        try:
            self._preview_capturer.close()
        except Exception:
            pass
        self._stop_preview_monitor()
        if self.session:
            try:
                self.session.abort()
            except Exception:
                pass
            self.session = None

    def _on_close(self):
        self._save_config()
        if hasattr(self, "help_tooltip"):
            self.help_tooltip.hide()
        if self.session and self.session.is_recording:
            resp = messagebox.askyesnocancel(
                "Gravação ativa",
                "Há uma gravação em andamento.\n\nSim: salvar e fechar\nNão: descartar e fechar\nCancelar: continuar gravando",
            )
            if resp is True:
                self._stop_and_save(close_after=True)
            elif resp is False:
                if self.badge:
                    self.badge.destroy()
                    self.badge = None
                self._force_cleanup()
                self._shutdown()
            return
        self._force_cleanup()
        self._shutdown()

    def _shutdown(self):
        if self.hotkey_tid:
            try:
                user32.PostThreadMessageW(self.hotkey_tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        self.root.destroy()


if __name__ == "__main__":
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ELETRO.GravadorLeve")
    except Exception:
        pass
    root = tk.Tk()
    app = GravadorApp(root)
    root.mainloop()
