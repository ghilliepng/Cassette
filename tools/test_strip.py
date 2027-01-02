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


def rect_origins(rx, ry, rw, rh):
    """Exact 6 edge/corner origins for a client-relative rect (rx, ry, rw, rh)."""
    sw = min(strip.MAXSQ, rw)
    return [
        (rx, ry),
        (rx, ry + rh - 1),
        (rx + rw - sw, ry + rh - 1),
        (rx + rw - sw, ry),
        (rx + (rw - sw) // 2, ry),
        (rx + (rw - sw) // 2, ry + rh - 1),
    ]


# -- _candidate_origins geometry --
pts = strip._candidate_origins((0, 0, 2560, 1440), [(0, 0, 2560, 1440)], None)
check("single normal 2560x1440 monitor -> exact 6 origins in fallback order",
      pts == rect_origins(0, 0, 2560, 1440), pts)

pts1080 = strip._candidate_origins((0, 0, 1920, 1080), [(0, 0, 1920, 1080)], None)
check("single normal 1920x1080 monitor -> exact 6 origins in fallback order",
      pts1080 == rect_origins(0, 0, 1920, 1080), pts1080)

# Narrow window (< MAXSQ wide): horizontal corners deduplicate cleanly to [(0, 0), (0, 199)]
pts_narrow = strip._candidate_origins((0, 0, 200, 200), [(0, 0, 1920, 1080)], None)
check("narrow window (< MAXSQ) deduplicates to [(0, 0), (0, 199)]",
      pts_narrow == [(0, 0), (0, 199)], pts_narrow)

# Equal-height dual monitors: (0, 0) first, both top-lefts ahead of secondary edges, all 12 origins present
pts = strip._candidate_origins(
    (0, 0, 3840, 1080),
    [(0, 0, 1920, 1080), (1920, 0, 3840, 1080)],
    [(0, 0, 3840, 1080)],
)
check("equal-height dual monitors -> top-lefts first, all 12 edge/corner origins included",
      pts[:2] == [(0, 0), (1920, 0)]
      and set(pts) == set(rect_origins(0, 0, 1920, 1080) + rect_origins(1920, 0, 1920, 1080))
      and len(pts) == 12, pts)

# Shorter left Workspace (1920x1080) bottom-aligned with taller right Mainhand (2560x1440).
# GDI CombineRgn splits this into two horizontal bands: [1920,0,4480,360] and [0,360,4480,1440].
pts = strip._candidate_origins(
    (0, 0, 4480, 1440),
    [(0, 360, 1920, 1440), (1920, 0, 4480, 1440)],
    [(1920, 0, 4480, 360), (0, 360, 4480, 1440)],
)
check("shorter left + taller right with GDI bands -> Mainhand and Workspace top-lefts first, all 12 origins, no void or seam",
      set(pts[:2]) == {(1920, 0), (0, 360)}
      and set(pts) == set(rect_origins(0, 360, 1920, 1080) + rect_origins(1920, 0, 2560, 1440))
      and all(y != 359 for _, y in pts) and (0, 0) not in pts, pts)

# Taller portrait left Workspace (1080x1920) + shorter right Mainhand (2560x1440) bottom-aligned.
# GDI merges Band 2 across both monitors: [0, 480, 3640, 1920], hiding x=1080 unless split per monitor.
pts = strip._candidate_origins(
    (0, 0, 3640, 1920),
    [(0, 0, 1080, 1920), (1080, 480, 3640, 1920)],
    [(0, 0, 1080, 480), (0, 480, 3640, 1920)],
)
check("taller portrait left + shorter right -> (0, 0) first, Mainhand (1080, 480) preserved, all 12 origins, no seam",
      pts[:2] == [(0, 0), (1080, 480)]
      and set(pts) == set(rect_origins(0, 0, 1080, 1920) + rect_origins(1080, 480, 2560, 1440))
      and all(y != 479 for _, y in pts), pts)

# Stacked monitors: narrower 1920x1080 top centered above 2560x1440 bottom Mainhand
pts = strip._candidate_origins(
    (0, 0, 2560, 2520),
    [(320, 0, 2240, 1080), (0, 1080, 2560, 2520)],
    [(320, 0, 2240, 1080), (0, 1080, 2560, 2520)],
)
check("stacked monitors with narrower top -> Mainhand (0, 1080) and Workspace (320, 0) first, all 12 origins, not (0, 0)",
      set(pts[:2]) == {(0, 1080), (320, 0)} and (0, 0) not in pts
      and set(pts) == set(rect_origins(320, 0, 1920, 1080) + rect_origins(0, 1080, 2560, 1440)), pts)

# Manual/FancyZones asymmetrical span (no SetWindowRgn) + negative virtual screen coords
pts = strip._candidate_origins(
    (-1920, -360, 2560, 1080),
    [(-1920, 0, 0, 1080), (0, -360, 2560, 1080)],
    None,
)
check("negative desktop coords without SetWindowRgn -> client-relative (0, 360) and (1920, 0) first, all 12 origins",
      set(pts[:2]) == {(0, 360), (1920, 0)}
      and set(pts) == set(rect_origins(0, 360, 1920, 1080) + rect_origins(1920, 0, 2560, 1440)), pts)

# WoW Forever paddedDualDisplay: left padding off-monitor, Mainhand center, Workspace right
pts = strip._candidate_origins(
    (-1920, 0, 4480, 1440),
    [(0, 0, 2560, 1440), (2560, 360, 4480, 1440)],
    [(0, 0, 2560, 360), (0, 360, 4480, 1440)],
)
check("paddedDualDisplay with off-monitor left padding -> Mainhand (1920, 0) + all Mainhand edges, not (0, 0)",
      (1920, 0) in pts[:2] and (0, 0) not in pts
      and set(rect_origins(1920, 0, 2560, 1440)).issubset(pts), pts)

# Single-monitor L-shaped SetWindowRgn cutout keeps exposed step corners and skips interior horizontal seam
pts = strip._candidate_origins(
    (0, 200, 3840, 2160),
    [(0, 0, 3840, 2160)],
    [(500, 200, 3840, 600), (0, 600, 3840, 2160)],
)
check("single-monitor L-shaped SetWindowRgn -> top-lefts (500, 0) and (0, 400), no interior seam at y=399 or (3510, 400)",
      pts[:2] == [(500, 0), (0, 400)]
      and (0, 1959) in pts and (3840 - strip.MAXSQ, 0) in pts and (3840 - strip.MAXSQ, 1959) in pts
      and all(y != 399 for _, y in pts) and (3840 - strip.MAXSQ, 400) not in pts, pts)

# Narrow 8px border-bleed sliver onto adjacent monitor is ignored
pts = strip._candidate_origins(
    (-8, 0, 2560, 1440),
    [(-1920, 0, 0, 1080), (0, 0, 2560, 1440)],
    None,
)
check("8px border bleed onto adjacent monitor is ignored",
      pts == rect_origins(8, 0, 2560, 1440), pts)

# Empty NULLREGION or degenerate client rect falls back safely to [(0, 0)]
check("NULLREGION falls back to [(0, 0)]",
      strip._candidate_origins((0, 0, 1920, 1080), [(0, 0, 1920, 1080)], []) == [(0, 0)])
check("empty client falls back to [(0, 0)]",
      strip._candidate_origins((0, 0, 0, 0), [(0, 0, 1920, 1080)], None) == [(0, 0)])

# decode() bounds safety on short buffers
short_msg = line(7, b"H")
check("decode handles short width >= message length cleanly",
      strip.decode(short_msg[:60 * 4], 60) == (7, b"H"))
check("decode returns None cleanly when buffer is truncated before message ends",
      strip.decode(short_msg[:10 * 4], 10) is None and strip.decode(b"", 0) is None)


# -- StripReader end-to-end with spanned origins, 6-edge fallback, stagger & occlusion --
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

    # Spanned window switches to Mainhand bottom-right (4150, 1439) (e.g. overlay on Mainhand top-left)
    grabs.clear()
    heard.clear()
    wins[10]["strips"] = {(4480 - strip.MAXSQ, 1439): line(3, b"BR")}
    reader.read()
    if not heard:   # if previous call landed on an odd tick, next even tick probes alternates
        reader.read()
    check("spanned window: finds strip at Mainhand bottom-right and caches it",
          heard == [(10, "BR")] and reader.origin.get(10) == (4480 - strip.MAXSQ, 1439), (heard, reader.origin))

    # Un-spans back to single monitor: seamlessly reads from (0, 0) and updates cache.
    grabs.clear()
    wins[10]["client"] = (1920, 0, 4480, 1440)
    wins[10]["rgn"] = None
    wins[10]["strips"] = {(0, 0): line(4, b"P")}
    reader.read()
    check("un-spanned back to single monitor: reads from (0, 0) and updates cache",
          heard[-1] == (10, "P") and reader.origin.get(10) == (0, 0), (heard, reader.origin))

    # 2. All 6 edge/corner presets on a normal 2560x1440 window + stagger cadence check.
    wins[10] = {
        "folder": r"W:\_retail_",
        "client": (0, 0, 2560, 1440),
        "monitors": [(0, 0, 2560, 1440)],
        "rgn": None,
        "strips": {},
        "down": False,
    }
    order_list[:] = [10]
    for idx, pt in enumerate(rect_origins(0, 0, 2560, 1440)):
        r2 = strip.StripReader(lambda data, w, out=heard: out.append((w.hwnd, data.decode())), lambda ws: None, lambda m: None)
        heard.clear()
        grabs.clear()
        wins[10]["strips"] = {pt: line(10 + idx, f"pos{idx}".encode())}
        r2.look()
        r2.read()   # tick 0 probes all origins immediately
        check(f"normal 2560x1440: reads preset #{idx} at {pt} and caches origin",
              heard == [(10, f"pos{idx}")] and r2.origin.get(10) == pt, (heard, r2.origin))
        # Next tick (tick 1, odd): cached origin read in 1 grab
        grabs.clear()
        wins[10]["strips"] = {pt: line(30 + idx, f"next{idx}".encode())}
        r2.read()
        check(f"normal 2560x1440: preset #{idx} cached origin read in single grab",
              heard[-1] == (10, f"next{idx}") and grabs == [(10, pt[0], pt[1])], (heard, grabs))

    # Stagger cadence: on an odd tick with idle cached origin, alternates are skipped (1 grab);
    # on the next even tick, alternates are probed and the new origin is found and cached.
    r_stag = strip.StripReader(lambda data, w: heard.append((w.hwnd, data.decode())), lambda ws: None, lambda m: None)
    heard.clear()
    wins[10]["strips"] = {(0, 0): line(50, b"first")}
    r_stag.look()
    r_stag.read()   # tick 0 (even): reads (0, 0), caches (0, 0)
    wins[10]["strips"] = {(0, 1439): line(51, b"moved")}
    grabs.clear()
    heard.clear()
    r_stag.read()   # tick 1 (odd): checks cached (0, 0) only -> 1 grab
    odd_grabs = list(grabs)
    r_stag.read()   # tick 2 (even): probes alternates -> finds (0, 1439)
    check("stagger cadence: odd tick probes cached origin only, even tick finds moved strip at bottom-left",
          odd_grabs == [(10, 0, 0)] and heard == [(10, "moved")] and r_stag.origin.get(10) == (0, 1439),
          (odd_grabs, heard, r_stag.origin))

    # 3. Front window has SetWindowRgn cutout exposing a second WoW window behind it at (0, 0).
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
        "strips": {(0, 0): line(60, b"behind")},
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

    # 4. Front window covers Workspace origin (0, 360) of back spanned window, NOT its Mainhand (1920, 0).
    order_list[:] = [20, 10]
    wins[10]["strips"] = {(1920, 0): line(61, b"mainhand"), (0, 360): line(62, b"covered")}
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

    # 5. Front window partially overlaps back window's top-left strip span [100, 330) -> top-left skipped, bottom-left read!
    wins[10] = {
        "folder": r"W:\_retail_",
        "client": (0, 0, 2560, 1440),
        "monitors": [(0, 0, 2560, 1440)],
        "rgn": None,
        "strips": {(0, 0): line(70, b"clipped"), (0, 1439): line(71, b"clear_bl")},
        "down": False,
    }
    wins[20] = {
        "folder": r"W:\_forever_",
        "client": (100, 0, 1500, 900),
        "monitors": [(0, 0, 2560, 1440)],
        "rgn": None,
        "strips": {},
        "down": False,
    }
    order_list[:] = [20, 10]
    r3 = strip.StripReader(lambda data, w: heard.append((w.hwnd, data.decode())), lambda ws: None, lambda m: None)
    r3.look()
    r3.read()   # order changed (0 -> 2)
    grabs.clear()
    heard.clear()
    r3.read()
    check("partially overlapped top-left strip span is skipped; clear bottom-left origin is read",
          heard == [(10, "clear_bl")] and (10, 0, 0) not in grabs and (10, 1115, 0) not in grabs,
          (heard, grabs))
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
