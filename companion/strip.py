"""Reading the addon's messages off the screen.

The addon draws a one-pixel-high line in the top-left corner of the WoW window for a moment.
Each colour channel of a pixel is fully on or off (3 bits a pixel). Pixels 0-1 are markers
(cyan, yellow), then come the bytes: sequence number, length, checksum, data. The checksum is
sequence, length and data bytes each weighted by position, mod 255, so any single wrong bit is
caught. (In-game tests showed single pixels land exactly where the addon puts them.)

Several WoW versions can be open at once: every WoW window is looked at, and the folder its
program runs from says which game is talking. It's the screen that's read, not the window, so a
window whose corner is behind another WoW window's isn't looked at: its corner shows the other
game's line.
"""
import ctypes
import os
import threading
import time
from collections import namedtuple
from ctypes import wintypes

import wowfind

SQ, MAXLEN = 1, 120            # pixel size of each 3-bit "square"; longest data in bytes
MAXSQ = 2 + (24 + 8 * MAXLEN + 2) // 3
WINDOW_CLASSES = ("waApplication Window", "GxWindowClass")  # WoW Forever 1.60, older clients

Window = namedtuple("Window", "hwnd folder")   # folder: the game's (its _retail_, say), "" if Windows won't say

_u, _g = ctypes.windll.user32, ctypes.windll.gdi32
_u.FindWindowW.restype = wintypes.HWND
_u.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
_u.IsWindow.argtypes = [wintypes.HWND]
_u.IsIconic.argtypes = [wintypes.HWND]
_u.IsWindowVisible.argtypes = [wintypes.HWND]
_u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_u.EnumWindows.argtypes = [_ENUM, wintypes.LPARAM]
_u.GetDC.restype = wintypes.HDC
_u.GetDC.argtypes = [wintypes.HWND]
_u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
_u.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
_g.CreateCompatibleDC.restype = wintypes.HDC
_g.CreateCompatibleDC.argtypes = [wintypes.HDC]
_g.CreateCompatibleBitmap.restype = wintypes.HBITMAP
_g.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
_g.SelectObject.restype = wintypes.HGDIOBJ
_g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
_g.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                      wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
_g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
_g.DeleteDC.argtypes = [wintypes.HDC]


class _BMI(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


_g.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                         ctypes.POINTER(_BMI), wintypes.UINT]


def wow_window():
    """Any WoW window, or None. Cheap: no list of every window is made."""
    for cls in WINDOW_CLASSES:
        hwnd = _u.FindWindowW(cls, None)
        if hwnd:
            return hwnd
    return None


def _handles():
    """Every window of WoW's classes, front to back."""
    out, name = [], ctypes.create_unicode_buffer(64)

    def visit(hwnd, _):
        if _u.GetClassNameW(hwnd, name, 64) and name.value in WINDOW_CLASSES:
            out.append(hwnd)
        return True
    _u.EnumWindows(_ENUM(visit), 0)
    return out


def _pid(hwnd):
    pid = wintypes.DWORD()
    _u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


_programs = {}   # (window, process) -> the program's file: asked once for each window


def wow_windows():
    """Every WoW window, front to back, with its game's folder."""
    global _programs
    known, out = {}, []
    for hwnd in _handles():
        who = (hwnd, _pid(hwnd))
        path = _programs.get(who) or wowfind.exe_path(who[1])
        if path:
            known[who] = path
            if not wowfind.is_wow(path):   # (another Blizzard game: they share the older class)
                continue
        out.append(Window(hwnd, os.path.dirname(path)))
    _programs = known
    return out


def _in_front_order(windows):
    """These windows, front to back. Stops looking through the PC's windows once they're all met."""
    left, out = {w.hwnd: w for w in windows}, []

    def visit(hwnd, _):
        w = left.pop(hwnd, None)
        if w:
            out.append(w)
        return bool(left)
    _u.EnumWindows(_ENUM(visit), 0)
    return out


def _corner(hwnd):
    """Where the window's client area starts on the screen: where the addon draws."""
    pt = wintypes.POINT(0, 0)
    _u.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y


def _frame(hwnd):
    """The window as seen on the screen: (left, top, right, bottom). GetWindowRect counts Windows'
    unseen resize borders too, which reach over a window placed right beside this one."""
    r = wintypes.RECT()
    try:
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) == 0:
            return r.left, r.top, r.right, r.bottom   # (9: DWMWA_EXTENDED_FRAME_BOUNDS)
    except (OSError, AttributeError):
        pass
    _u.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _visible(hwnd):
    return bool(_u.IsWindowVisible(hwnd))


def _exists(hwnd):
    return bool(_u.IsWindow(hwnd))


def _shown(hwnd):
    return _exists(hwnd) and not _u.IsIconic(hwnd)


def readable(windows):
    """(the windows whose line can be read, the order they're in). With one window up, that's it.
    With several, those whose corner no other WoW window covers; of two copies of the same game,
    only the front one (they share the addon's folder, so only one can be answered)."""
    up = [w for w in windows if _shown(w.hwnd)]
    if len(up) < 2:
        return up, [w.hwnd for w in up]
    up = _in_front_order([w for w in up if _visible(w.hwnd)])
    out, frames, folders = [], [], set()
    for w in up:
        x, y = _corner(w.hwnd)
        covered = any(left <= x < right and top <= y < bottom for left, top, right, bottom in frames)
        if not covered and w.folder not in folders:
            out.append(w)
        frames.append(_frame(w.hwnd))
        folders.add(w.folder)
    return out, [w.hwnd for w in up]


def grab(hwnd, w, h, x=0, y=0):
    """w x h pixels of the window's client area from (x, y) (top-left by default), as top-down
    BGRA bytes."""
    pt = wintypes.POINT(x, y)
    _u.ClientToScreen(hwnd, ctypes.byref(pt))
    sdc = _u.GetDC(None)
    mdc = _g.CreateCompatibleDC(sdc)
    bmp = _g.CreateCompatibleBitmap(sdc, w, h)
    old = _g.SelectObject(mdc, bmp)
    _g.BitBlt(mdc, 0, 0, w, h, sdc, pt.x, pt.y, 0x00CC0020)  # SRCCOPY
    bmi = _BMI(ctypes.sizeof(_BMI), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = (ctypes.c_ubyte * (w * h * 4))()
    _g.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
    _g.SelectObject(mdc, old)
    _g.DeleteObject(bmp)
    _g.DeleteDC(mdc)
    _u.ReleaseDC(None, sdc)
    return bytes(buf)


def checksum(seq, data):
    return sum(v * (k + 1) for k, v in enumerate([seq, len(data), *data])) % 255


def _level(v):
    return 1 if v > 191 else 0 if v < 64 else None


def decode(buf, w):
    """(seq, data bytes) for a readable message, else None."""
    def square(i):
        o = i * 4  # pixel i of the top row
        return _level(buf[o + 2]), _level(buf[o + 1]), _level(buf[o])

    if square(0) != (0, 1, 1) or square(1) != (1, 1, 0):
        return None
    bits = []

    def need(n):
        while len(bits) < n:
            i = 2 + len(bits) // 3
            if i >= MAXSQ:
                return False
            s = square(i)
            if None in s:
                return False
            bits.extend(s)
        return True

    def byte(k):
        return int("".join(map(str, bits[k * 8:k * 8 + 8])), 2)

    if not need(24):
        return None
    seq, length, check = byte(0), byte(1), byte(2)
    if length > MAXLEN or not need(24 + 8 * length):
        return None
    data = bytes(byte(3 + i) for i in range(length))
    if checksum(seq, data) != check:
        return None
    return seq, data


class StripReader(threading.Thread):
    """Calls on_message(data, window) for every new message the addon shows in any WoW window, and
    on_windows(windows) every few seconds with the WoW windows that are open (and as soon as one
    closes). Looks about 20 times a second."""

    LOOK = 5   # seconds between looks for WoW windows opened or closed

    def __init__(self, on_message, on_windows, log):
        super().__init__(daemon=True, name="strip")
        self.on_message, self.on_windows, self.log = on_message, on_windows, log
        self.stop = threading.Event()
        self.windows, self.looked, self.barren = [], 0.0, False
        self.order = []    # the windows up at the last read, front to back
        self.last = {}     # window -> its last message

    def run(self):
        while not self.stop.is_set():
            time.sleep(0.05)
            try:
                self.look()
                self.read()
            except Exception as e:  # a failed screen read must never stop the reader
                self.log(f"screen read failed: {e}")
                time.sleep(1)

    def look(self):
        """Which WoW windows are there? Asked every LOOK seconds, when one closes, and (cheaply)
        all the time while there are none."""
        now = time.time()
        due = now - self.looked > self.LOOK or any(not _exists(w.hwnd) for w in self.windows)
        if not due and (self.windows or self.barren or not wow_window()):
            return
        self.looked = now
        self.windows = wow_windows()
        self.barren = not self.windows   # (something has a WoW window's class but isn't WoW: no hurry)
        open_ = {w.hwnd for w in self.windows}
        self.last = {h: m for h, m in self.last.items() if h in open_}
        self.on_windows(self.windows)

    def read(self):
        windows, order = readable(self.windows)
        # Windows just changed places: the screen can still show the one that was in front for a
        # moment, and its line mustn't be taken for the other's. The line stays for a few looks.
        moved, self.order = order != self.order and max(len(order), len(self.order)) > 1, order
        if moved:
            return
        for w in windows:
            got = decode(grab(w.hwnd, MAXSQ * SQ, SQ), MAXSQ * SQ)
            if not got or got == self.last.get(w.hwnd):
                continue
            if len(order) > 1 and readable(self.windows)[1] != order:
                return   # (they changed places while it was read: read again at the next look)
            self.last[w.hwnd] = got
            try:
                self.on_message(got[1], w)
            except Exception as e:
                self.log(f"message failed: {got[1]!r}: {e}")
