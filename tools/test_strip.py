"""Strip origin detection and multi-monitor / Offhand compatibility (companion/strip.py).

Run with the companion's Python:  companion\\.venv\\Scripts\\python.exe tools\\test_strip.py
Uses pure geometry inputs and stand-in windows; nothing on this PC is modified.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "companion"))
import strip  # noqa: E402

failures = []


def check(label, cond, detail=""):
    print(("OK   " if cond else "FAIL ") + label + ("" if cond else f"  ({detail})"))
    if not cond:
        failures.append(label)


def line(seq, data):
    raw = [seq, len(data), strip.checksum(seq, data), *data]
    bits = "".join(f"{b:08b}" for b in raw)
    bits += "0" * (-len(bits) % 3)
    px = [(0, 1, 1), (1, 1, 0)] + [tuple(int(b) for b in bits[i:i + 3]) for i in range(0, len(bits), 3)]
    px += [(0, 0, 0)] * (strip.MAXSQ - len(px))
    return b"".join(bytes([b * 255, g * 255, r * 255, 255]) for r, g, b in px)


# -- _candidate_origins geometry --
pts = strip._candidate_origins((0, 0, 2560, 1440), [(0, 0, 2560, 1440)], None)
check("single normal monitor -> [(0, 0)]", pts == [(0, 0)], pts)

# Equal-height dual monitors: (0, 0) prioritized first
pts = strip._candidate_origins(
    (0, 0, 3840, 1080),
    [(0, 0, 1920, 1080), (1920, 0, 3840, 1080)],
    [(0, 0, 3840, 1080)],
)
check("equal-height dual monitors -> (0, 0) first, second monitor included",
      pts == [(0, 0), (1920, 0)], pts)

# Shorter left Workspace (1920x1080) bottom-aligned with taller right Mainhand (2560x1440).
# GDI CombineRgn splits this into two horizontal bands: [1920,0,4480,360] and [0,360,4480,1440].
pts = strip._candidate_origins(
    (0, 0, 4480, 1440),
    [(0, 360, 1920, 1440), (1920, 0, 4480, 1440)],
    [(1920, 0, 4480, 360), (0, 360, 4480, 1440)],
)
check("shorter left + taller right with GDI bands -> Mainhand (1920, 0) and Workspace (0, 360), no void or seam",
      set(pts) == {(1920, 0), (0, 360)} and len(pts) == 2, pts)

# Taller portrait left Workspace (1080x1920) + shorter right Mainhand (2560x1440) bottom-aligned.
# GDI merges Band 2 across both monitors: [0, 480, 3640, 1920], hiding x=1080 unless split per monitor.
pts = strip._candidate_origins(
    (0, 0, 3640, 1920),
    [(0, 0, 1080, 1920), (1080, 480, 3640, 1920)],
    [(0, 0, 1080, 480), (0, 480, 3640, 1920)],
)
check("taller portrait left + shorter right -> (0, 0) first AND Mainhand (1080, 480) preserved despite GDI band merge",
      pts == [(0, 0), (1080, 480)], pts)

# Stacked monitors: narrower 1920x1080 top centered above 2560x1440 bottom Mainhand
pts = strip._candidate_origins(
    (0, 0, 2560, 2520),
    [(320, 0, 2240, 1080), (0, 1080, 2560, 2520)],
    [(320, 0, 2240, 1080), (0, 1080, 2560, 2520)],
)
check("stacked monitors with narrower top -> Mainhand (0, 1080) and Workspace (320, 0), not (0, 0)",
      set(pts) == {(0, 1080), (320, 0)} and (0, 0) not in pts, pts)

# Manual/FancyZones asymmetrical span (no SetWindowRgn) + negative virtual screen coords
pts = strip._candidate_origins(
    (-1920, -360, 2560, 1080),
    [(-1920, 0, 0, 1080), (0, -360, 2560, 1080)],
    None,
)
check("negative desktop coords without SetWindowRgn -> client-relative (0, 360) and (1920, 0)",
      set(pts) == {(0, 360), (1920, 0)}, pts)

# WoW Forever paddedDualDisplay: left padding off-monitor, Mainhand center, Workspace right
pts = strip._candidate_origins(
    (-1920, 0, 4480, 1440),
    [(0, 0, 2560, 1440), (2560, 360, 4480, 1440)],
    [(0, 0, 2560, 360), (0, 360, 4480, 1440)],
)
check("paddedDualDisplay with off-monitor left padding -> Mainhand (1920, 0), not (0, 0)",
      (1920, 0) in pts and (0, 0) not in pts, pts)

# Single-monitor L-shaped SetWindowRgn cutout keeps both exposed step corners
pts = strip._candidate_origins(
    (0, 200, 3840, 2160),
    [(0, 0, 3840, 2160)],
    [(500, 200, 3840, 600), (0, 600, 3840, 2160)],
)
check("single-monitor L-shaped SetWindowRgn -> both (500, 0) and (0, 400)",
      pts == [(500, 0), (0, 400)], pts)

# Narrow 8px border-bleed sliver onto adjacent monitor is ignored
pts = strip._candidate_origins(
    (-8, 0, 2560, 1440),
    [(-1920, 0, 0, 1080), (0, 0, 2560, 1440)],
    None,
)
check("8px border bleed onto adjacent monitor is ignored", pts == [(8, 0)], pts)

# Empty NULLREGION or degenerate client rect falls back safely to [(0, 0)]
check("NULLREGION falls back to [(0, 0)]",
      strip._candidate_origins((0, 0, 1920, 1080), [(0, 0, 1920, 1080)], []) == [(0, 0)])
check("empty client falls back to [(0, 0)]",
      strip._candidate_origins((0, 0, 0, 0), [(0, 0, 1920, 1080)], None) == [(0, 0)])


# -- StripReader end-to-end with spanned origins and region-aware occlusion --
saved = {name: getattr(strip, name) for name in (
    "_exists", "_shown", "_visible", "_corner", "_frame", "_origins",
    "_cover_rects", "_in_front_order", "grab", "wow_window", "wow_windows")}
try:
    wins = {}
    order_list = []
    grabs = []

    strip._exists = lambda h: h in wins
    strip._shown = lambda h: h in wins and not wins[h]["down"]
    strip._visible = lambda h: True
    strip._corner = lambda h: wins[h]["client"][:2]
    strip._frame = lambda h: wins[h]["client"]
    strip._origins = lambda h: strip._candidate_origins(
        wins[h]["client"], wins[h]["monitors"], wins[h]["rgn"])
    strip._cover_rects = lambda h: (
        [wins[h]["client"]] if wins[h]["rgn"] is None
        else [r for rr in wins[h]["rgn"] if (r := strip._intersect(wins[h]["client"], rr))]
    )
    strip._in_front_order = lambda ws: [w for h in order_list for w in ws if w.hwnd == h]
    strip.wow_window = lambda: order_list[0] if order_list else None
    strip.wow_windows = lambda: [strip.Window(h, wins[h]["folder"]) for h in order_list]

    def fake_grab(hwnd, w, h, x=0, y=0):
        grabs.append((hwnd, x, y))
        msg = wins[hwnd]["strips"].get((x, y))
        return msg if msg else bytes(4 * w)

    strip.grab = fake_grab

    # 1. Spanned asymmetrical window with strip at Mainhand (1920, 0); (0, 0) is dead void.
    wins[10] = {
        "folder": r"W:\_retail_",
        "client": (0, 0, 4480, 1440),
        "monitors": [(0, 360, 1920, 1440), (1920, 0, 4480, 1440)],
        "rgn": [(1920, 0, 4480, 360), (0, 360, 4480, 1440)],
        "strips": {(1920, 0): line(1, b"H")},
        "down": False,
    }
    order_list[:] = [10]
    heard = []
    reader = strip.StripReader(lambda data, w: heard.append((w.hwnd, data.decode())), lambda ws: None, lambda m: None)
    reader.look()
    reader.read()
    check("spanned window: reads strip at Mainhand (1920, 0) when (0, 0) is void",
          heard == [(10, "H")] and reader.origin.get(10) == (1920, 0), (heard, reader.origin))

    # Next message: cached origin (1920, 0) is tried FIRST (only 1 grab needed).
    grabs.clear()
    wins[10]["strips"][(1920, 0)] = line(2, b"N")
    reader.read()
    check("cached origin is checked first (single grab)",
          heard == [(10, "H"), (10, "N")] and grabs == [(10, 1920, 0)], (heard, grabs))

    # Un-spans back to single monitor: seamlessly reads from (0, 0) and updates cache.
    grabs.clear()
    wins[10]["client"] = (1920, 0, 4480, 1440)
    wins[10]["rgn"] = None
    wins[10]["strips"] = {(0, 0): line(3, b"P")}
    reader.read()
    check("un-spanned back to single monitor: reads from (0, 0) and updates cache",
          heard[-1] == (10, "P") and reader.origin.get(10) == (0, 0), (heard, reader.origin))

    # 2. Front window has SetWindowRgn cutout exposing a second WoW window behind it at (0, 0).
    wins[10] = {
        "folder": r"W:\_retail_",
        "client": (0, 0, 4480, 1440),
        "monitors": [(0, 360, 1920, 1440), (1920, 0, 4480, 1440)],
        "rgn": [(1920, 0, 4480, 360), (0, 360, 4480, 1440)],
        "strips": {},
        "down": False,
    }
    wins[20] = {
        "folder": r"W:\_forever_",
        "client": (0, 0, 1280, 720),
        "monitors": [(0, 0, 1920, 1440)],
        "rgn": None,
        "strips": {(0, 0): line(4, b"behind")},
        "down": False,
    }
    order_list[:] = [10, 20]
    reader.looked = 0
    reader.look()
    reader.read()   # order changed (1 -> 2 windows), skipped once by design
    heard.clear()
    reader.read()
    check("back window sitting in front window's SetWindowRgn cutout is still readable",
          heard == [(20, "behind")], heard)

    # 3. Front window covers Workspace origin (0, 360) of back spanned window, NOT its Mainhand (1920, 0).
    order_list[:] = [20, 10]
    wins[10]["strips"] = {(1920, 0): line(5, b"mainhand"), (0, 360): line(6, b"covered")}
    wins[20]["strips"] = {}
    reader.origin.clear()
    reader.looked = 0
    reader.look()
    reader.read()   # order changed
    grabs.clear()
    heard.clear()
    reader.read()
    check("covered origin of spanned back window is skipped; uncovered Mainhand origin is read",
          heard == [(10, "mainhand")] and (10, 0, 360) not in grabs, (heard, grabs))
finally:
    for name, val in saved.items():
        setattr(strip, name, val)

# -- Real Win32 smoke checks on this PC --
mons = strip._monitors()
check("real Win32 _monitors() returns valid display rects",
      isinstance(mons, list) and len(mons) >= 1 and all(r > l and b > t for l, t, r, b in mons), mons)
check("real Win32 _origins(0) safely falls back to [(0, 0)]", strip._origins(0) == [(0, 0)])

print()
print("ALL PASSED" if not failures else f"{len(failures)} FAILED")
sys.exit(1 if failures else 0)
