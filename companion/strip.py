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
import struct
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
_u.GetWindowRect.restype = wintypes.BOOL
_u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_u.GetClientRect.restype = wintypes.BOOL
_u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_u.GetWindowRgn.restype = ctypes.c_int
_u.GetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN]
_ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_u.EnumWindows.argtypes = [_ENUM, wintypes.LPARAM]
_MON_ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                               ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
_u.EnumDisplayMonitors.restype = wintypes.BOOL
_u.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT), _MON_ENUM, wintypes.LPARAM]
_u.GetDC.restype = wintypes.HDC
_u.GetDC.argtypes = [wintypes.HWND]
_u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
_u.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
_g.CreateRectRgn.restype = wintypes.HRGN
_g.CreateRectRgn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
_g.GetRegionData.restype = wintypes.DWORD
_g.GetRegionData.argtypes = [wintypes.HRGN, wintypes.DWORD, ctypes.c_void_p]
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


def _intersect(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    return (x1, y1, x2, y2) if x2 > x1 and y2 > y1 else None


def _monitors():
    """Every display monitor's screen rectangle: [(left, top, right, bottom), ...]."""
    out = []

    def visit(_hmon, _hdc, lprc, _data):
        if lprc:
            r = lprc.contents
            out.append((r.left, r.top, r.right, r.bottom))
        return True
    _u.EnumDisplayMonitors(None, None, _MON_ENUM(visit), 0)
    return out


def _window_rgn_rects(hwnd):
    """The window's SetWindowRgn clip rectangles in screen coordinates, or None if it has no region."""
    hrgn = _g.CreateRectRgn(0, 0, 0, 0)
    if not hrgn:
        return None
    try:
        kind = _u.GetWindowRgn(hwnd, hrgn)
        if kind == 0:      # ERROR: no region set
            return None
        if kind == 1:      # NULLREGION: nothing visible
            return []
        size = _g.GetRegionData(hrgn, 0, None)
        if size < 32:
            return None
        buf = (ctypes.c_ubyte * size)()
        if not _g.GetRegionData(hrgn, size, buf):
            return None
        raw = bytes(buf)
        _, _, count, _ = struct.unpack_from("<4I", raw, 0)
        wr = wintypes.RECT()
        if not _u.GetWindowRect(hwnd, ctypes.byref(wr)):
            return None
        out = []
        for i in range(count):
            off = 32 + i * 16
            if off + 16 > size:
                break
            x1, y1, x2, y2 = struct.unpack_from("<4i", raw, off)
            out.append((wr.left + x1, wr.top + y1, wr.left + x2, wr.top + y2))
        return out
    finally:
        _g.DeleteObject(hrgn)


def _coalesce_vertical(rects):
    """Merge vertically contiguous rectangles sharing the same horizontal span (x1, x2).
    GDI GetRegionData splits asymmetrical regions into horizontal scanline bands, so a single
    monitor's visible area often arrives as stacked bands of identical width."""
    if len(rects) < 2:
        return list(rects)
    ordered = sorted(rects, key=lambda r: (r[0], r[2], r[1], r[3]))
    out = [ordered[0]]
    for x1, y1, x2, y2 in ordered[1:]:
        px1, py1, px2, py2 = out[-1]
        if px1 == x1 and px2 == x2 and py2 >= y1:
            out[-1] = (px1, py1, px2, max(py2, y2))
        else:
            out.append((x1, y1, x2, y2))
    out.sort(key=lambda r: (r[1], r[0]))
    return out


def _candidate_origins(client, monitors, rgn_rects=None):
    """Client-relative (ox, oy) origins where the addon's strip can sit on screen.
    For each visible monitor/region rectangle (x1, y1, x2, y2), yields up to 6 edge/corner
    origins matching Strip.lua (topleft, bottomleft, bottomright, topright, topcenter,
    bottomcenter), skipping interior GDI scanline seams. Prioritizes (0, 0) first, then other
    top-left origins, then secondary edges/corners."""
    cx, cy, cx2, cy2 = client
    cw, ch = cx2 - cx, cy2 - cy
    if cw <= 0 or ch <= 0:
        return [(0, 0)]
    min_w = min(64, cw)
    mon_rects = [r for m in monitors if (r := _intersect(client, m))] if monitors else [client]
    if not mon_rects:
        return [(0, 0)]
    primary, secondary = [], []

    def add_primary(pt):
        if pt not in primary:
            if pt in secondary:
                secondary.remove(pt)
            primary.append(pt)

    def add_secondary(pt):
        if pt not in primary and pt not in secondary:
            secondary.append(pt)

    for mp in mon_rects:
        sub = [mp] if rgn_rects is None else [r for rr in rgn_rects if (r := _intersect(mp, rr))]
        sub = _coalesce_vertical(sub)
        for x1, y1, x2, y2 in sub:
            rw, rh = x2 - x1, y2 - y1
            if rw < min_w or rh <= 0:
                continue
            strip_w = min(MAXSQ, rw)
            rx_l = x1
            rx_r = x2 - strip_w
            rx_c = x1 + (rw - strip_w) // 2

            def top_clear(px):
                return not any(ax1 <= px < ax2 and ay2 == y1 for ax1, ay1, ax2, ay2 in sub)

            def bot_clear(px):
                return not any(ax1 <= px < ax2 and ay1 == y2 for ax1, ay1, ax2, ay2 in sub)

            if top_clear(rx_l):
                add_primary((rx_l - cx, y1 - cy))
            if bot_clear(rx_l):
                add_secondary((rx_l - cx, y2 - 1 - cy))
            if bot_clear(rx_r):
                add_secondary((rx_r - cx, y2 - 1 - cy))
            if top_clear(rx_r):
                add_secondary((rx_r - cx, y1 - cy))
            if top_clear(rx_c):
                add_secondary((rx_c - cx, y1 - cy))
            if bot_clear(rx_c):
                add_secondary((rx_c - cx, y2 - 1 - cy))

    if (0, 0) in primary:
        primary.remove((0, 0))
        primary.insert(0, (0, 0))
    pts = primary + secondary
    return pts if pts else [(0, 0)]


def _client_width(hwnd):
    """Client width in physical pixels, or None if unavailable (e.g. stand-in handle)."""
    r = wintypes.RECT()
    if not _u.GetClientRect(hwnd, ctypes.byref(r)) or r.right <= 0:
        return None
    return r.right


def _origins(hwnd):
    """Client-relative (ox, oy) points to check for this window's strip."""
    r = wintypes.RECT()
    if not _u.GetClientRect(hwnd, ctypes.byref(r)) or r.right <= 0 or r.bottom <= 0:
        return [(0, 0)]
    cx, cy = _corner(hwnd)
    return _candidate_origins((cx, cy, cx + r.right, cy + r.bottom), _monitors(), _window_rgn_rects(hwnd))


def _cover_rects(hwnd):
    """Screen rectangles this window occupies (respecting SetWindowRgn if set)."""
    frame = _frame(hwnd)
    rgn = _window_rgn_rects(hwnd)
    if rgn is None:
        return [frame]
    return [r for rr in rgn if (r := _intersect(frame, rr))]


def _readable_origins(windows):
    """([(window, origins), ...], order): each readable window with its uncovered client-relative
    strip origins, and the front-to-back order of all shown windows."""
    up = [w for w in windows if _shown(w.hwnd)]
    if len(up) < 2:
        return [(w, _origins(w.hwnd)) for w in up], [w.hwnd for w in up]
    up = _in_front_order([w for w in up if _visible(w.hwnd)])
    out, covers, folders = [], [], set()
    for w in up:
        cx, cy = _corner(w.hwnd)
        right_edge = _frame(w.hwnd)[2]
        pts = []
        for ox, oy in _origins(w.hwnd):
            sx, sy = cx + ox, cy + oy
            span = min(MAXSQ * SQ, max(1, right_edge - sx))
            if not any(top <= sy < bottom and sx < right and left < sx + span
                       for left, top, right, bottom in covers):
                pts.append((ox, oy))
        if pts and w.folder not in folders:
            out.append((w, pts))
        covers.extend(_cover_rects(w.hwnd))
        folders.add(w.folder)
    return out, [w.hwnd for w in up]


def readable(windows):
    """(the windows whose line can be read, the order they're in). With one window up, that's it.
    With several, those whose strip corner no other WoW window covers; of two copies of the same
    game, only the front one (they share the addon's folder, so only one can be answered)."""
    items, order = _readable_origins(windows)
    return [w for w, _ in items], order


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
    limit = min(MAXSQ, w, len(buf) // 4)
    if limit < 2:
        return None

    def square(i):
        o = i * 4  # pixel i of the top row
        return _level(buf[o + 2]), _level(buf[o + 1]), _level(buf[o])

    if square(0) != (0, 1, 1) or square(1) != (1, 1, 0):
        return None
    bits = []

    def need(n):
        while len(bits) < n:
            i = 2 + len(bits) // 3
            if i >= limit:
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
        self.origin = {}   # window -> last (ox, oy) where a message was read
        self._tick = 0     # alternates full-origin probes on even ticks (10 Hz) vs primary-only (20 Hz)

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
        self.origin = {h: o for h, o in self.origin.items() if h in open_}
        self.on_windows(self.windows)

    def read(self):
        items, order = _readable_origins(self.windows)
        # Windows just changed places: the screen can still show the one that was in front for a
        # moment, and its line mustn't be taken for the other's. The line stays for a few looks.
        moved, self.order = order != self.order and max(len(order), len(self.order)) > 1, order
        if moved:
            return
        probe_all = (self._tick % 2 == 0)
        self._tick += 1
        for w, pts in items:
            prev = self.origin.get(w.hwnd)
            if prev in pts and pts[0] != prev:
                pts = [prev] + [p for p in pts if p != prev]
            check_pts = pts if probe_all else pts[:1]
            cw = _client_width(w.hwnd)
            for ox, oy in check_pts:
                if cw is not None:
                    avail = cw - ox
                    if avail < 2:
                        continue
                    gw = min(MAXSQ, avail) * SQ
                else:
                    gw = MAXSQ * SQ
                buf = grab(w.hwnd, gw, SQ) if (ox, oy) == (0, 0) else grab(w.hwnd, gw, SQ, ox, oy)
                got = decode(buf, gw)
                if not got:
                    continue
                self.origin[w.hwnd] = (ox, oy)
                if got == self.last.get(w.hwnd):
                    break
                if len(order) > 1 and readable(self.windows)[1] != order:
                    return   # (they changed places while it was read: read again at the next look)
                self.last[w.hwnd] = got
                try:
                    self.on_message(got[1], w)
                except Exception as e:
                    self.log(f"message failed: {got[1]!r}: {e}")
                break
