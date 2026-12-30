"""End to end: the addon's real strip code (Strip.lua, in the WoW stand-in) draws messages; the
companion's real decoder (strip.decode) reads them back from those pixels.
Usage: python test_strip.py <addon dir> <wowmock.lua>"""
import os
import struct
import sys

from lupa import lua51

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "companion"))
import strip as strip_mod  # noqa: E402

lua = lua51.LuaRuntime(unpack_returned_tuples=True)
d = sys.argv[1]
lua.execute(open(sys.argv[2], encoding="utf-8").read())
JB = lua.table()
for name in lua.eval("ADDON_FILES").values():
    lua.eval("loadstring")(open(f"{d}/{name}.lua", encoding="utf-8").read(), "@" + name)("Cassette", JB)
lua.execute('_mock_fire("ADDON_LOADED", "Cassette"); _mock_fire("PLAYER_ENTERING_WORLD", true, false); _mock_update(2)')


def screen():
    """The strip's pixels as the screen grab would see them (top row, BGRA)."""
    strip = lua.eval("CassetteStrip")
    w = strip_mod.MAXSQ
    buf = bytearray(w * 4)
    if not strip or not strip.shown:
        return bytes(buf), w
    for i, t in enumerate(strip.children.values()):
        if t.shown is False or t.color is None:
            continue
        r, g, b = (round(t.color[k] * 255) for k in (1, 2, 3))
        buf[i * 4:i * 4 + 4] = bytes((b, g, r, 255))
    return bytes(buf), w


failed = False


def check(label, ok):
    global failed
    print(("OK   " if ok else "FAIL ") + label)
    failed |= not ok


for cmd, arg in [("N", None), ("PL", "12 3"), ("FD", "linkin park"), ("FD", "千本桜 ミク"), ("D", "30"), ("H", None)]:
    lua.execute(f'Cassette:Send({cmd!r}, {repr(arg) if arg else "nil"})')
    buf, w = screen()
    got = strip_mod.decode(buf, w)
    if not got:
        check(f"{cmd} {arg or ''}: read back", False)
        continue
    data = got[1]
    t, nonce, mail, rec, art, view, ppu = struct.unpack(">7H", data[:14])
    text = data[14:].decode("utf-8")
    want = cmd + (" " + arg if arg else "")
    width = sum(1 for t in lua.eval("CassetteStrip").children.values() if t.shown is not False)
    check(f"{ascii(want)}: read back exactly ({width} pixels wide), session {nonce}, mail {mail}, ppu {ppu}",
          text == want and nonce == lua.eval("Cassette.nonce") and view >= 1)
    lua.execute("_mock_update(0.3)")  # let it go before the next

lua.execute("_mock_update(1)")
check("the line is gone once there's nothing to say", not lua.eval("CassetteStrip").shown)


# -- Offhand compatibility: placement, stale GetPhysicalScreenSize, and geometry callback --
def approx(a, b, tol=1e-4):
    return abs(a - b) <= tol


def anchor_xy():
    a = lua.eval("CassetteStrip.anchor")
    return a[4], a[5]


def pixel_unit():
    return lua.eval("CassetteStrip.children[1].w")


# 1. Default unspanned: (0, 0), unit = 768 / 1440, PPU100 = round(0.64 * 1440 / 768 * 100) = 120
lua.execute('Cassette:Send("H", nil)')
x, y = anchor_xy()
check("unspanned: anchored at (0, 0) with standard unit and PPU100",
      approx(x, 0) and approx(y, 0) and approx(pixel_unit(), 768 / 1440) and lua.eval("Cassette:PPU100()") == 120)
lua.execute("_mock_update(0.3)")

# 2. Offhand equal-height dual monitor span -> (0, 0) is visible, stays at (0, 0)
lua.execute('''
_OFFHAND_CB = nil
_OFFHAND_METRICS = {
  isSpanned = true,
  physicalWidth = 3840, physicalHeight = 1080,
  workspacePixelLeft = 0, workspacePixelBottom = 0, workspacePixelWidth = 1920, workspacePixelHeight = 1080,
  gamePixelLeft = 1920, gamePixelBottom = 0, gamePixelWidth = 1920, gamePixelHeight = 1080,
}
Offhand = {
  API = {
    GetViewportMetrics = function() return _OFFHAND_METRICS end,
    RegisterWorkspaceGeometryCallback = function(owner, cb) _OFFHAND_CB = cb end,
  },
}
Cassette:Send("H", nil)
''')
x, y = anchor_xy()
check("Offhand equal-height span: keeps (0, 0) and uses spanned height 1080",
      approx(x, 0) and approx(y, 0) and approx(pixel_unit(), 768 / 1080) and lua.eval("_OFFHAND_CB ~= nil"))
lua.execute("_mock_update(0.3)")

# 3. Offhand single-monitor ultrawide split -> (0, 0) is visible, stays at (0, 0)
lua.execute('''
_OFFHAND_METRICS = {
  isSpanned = true,
  physicalWidth = 3440, physicalHeight = 1440,
  workspacePixelLeft = 0, workspacePixelBottom = 0, workspacePixelWidth = 1000, workspacePixelHeight = 1440,
  gamePixelLeft = 1000, gamePixelBottom = 0, gamePixelWidth = 2440, gamePixelHeight = 1440,
}
Cassette:Send("H", nil)
''')
x, y = anchor_xy()
check("Offhand single-monitor ultrawide split: keeps (0, 0)", approx(x, 0) and approx(y, 0))
lua.execute("_mock_update(0.3)")

# 4. Offhand shorter left Workspace (1920x1080) + taller right Mainhand (2560x1440): (0, 0) is void -> Mainhand (1920, 0)
lua.execute('''
_OFFHAND_METRICS = {
  isSpanned = true,
  physicalWidth = 4480, physicalHeight = 1440,
  workspacePixelLeft = 0, workspacePixelBottom = 0, workspacePixelWidth = 1920, workspacePixelHeight = 1080,
  gamePixelLeft = 1920, gamePixelBottom = 0, gamePixelWidth = 2560, gamePixelHeight = 1440,
}
Cassette:Send("H", nil)
''')
x, y = anchor_xy()
u = 768 / 1440
check("Offhand shorter left + taller right: moves strip to Mainhand (1920, 0)",
      approx(x, 1920 * u) and approx(y, 0) and approx(pixel_unit(), u))
lua.execute("_mock_update(0.3)")

# 5. Offhand stacked span with stale GetPhysicalScreenSize() (still returns 2560x1440 while window is 2560x2520)
lua.execute('''
_OFFHAND_METRICS = {
  isSpanned = true,
  physicalWidth = 2560, physicalHeight = 2520,
  workspacePixelLeft = 320, workspacePixelBottom = 1440, workspacePixelWidth = 1920, workspacePixelHeight = 1080,
  gamePixelLeft = 0, gamePixelBottom = 0, gamePixelWidth = 2560, gamePixelHeight = 1440,
}
_OFFHAND_CB()
''')
x, y = anchor_xy()
u = 768 / 2520
check("Offhand stacked span + stale GetPhysicalScreenSize: callback repositions to (0, -1080*u) with true height & PPU100",
      approx(x, 0) and approx(y, -1080 * u) and approx(pixel_unit(), u) and lua.eval("Cassette:PPU100()") == 210)

# 6. Multi-region workspaceRegions covers (0, 0) even when primary workspacePixel* is on the right -> stays at (0, 0)
lua.execute('''
_OFFHAND_METRICS = {
  isSpanned = true,
  physicalWidth = 5760, physicalHeight = 1080,
  workspacePixelLeft = 3840, workspacePixelBottom = 0, workspacePixelWidth = 1920, workspacePixelHeight = 1080,
  gamePixelLeft = 1920, gamePixelBottom = 0, gamePixelWidth = 1920, gamePixelHeight = 1080,
  workspaceRegions = {
    { pixelX = 0, pixelY = 0, pixelWidth = 1920, pixelHeight = 1080 },
    { pixelX = 3840, pixelY = 0, pixelWidth = 1920, pixelHeight = 1080 },
  },
}
_OFFHAND_CB()
''')
x, y = anchor_xy()
check("Offhand workspaceRegions covering (0, 0): keeps (0, 0)", approx(x, 0) and approx(y, 0))

# 7. Erroring or unspanned Offhand falls back cleanly to (0, 0) and GetPhysicalScreenSize()
lua.execute('''
Offhand.API.GetViewportMetrics = function() error("boom") end
Cassette:Send("H", nil)
''')
x, y = anchor_xy()
check("Offhand erroring GetViewportMetrics: falls back cleanly to (0, 0) and 1440",
      approx(x, 0) and approx(y, 0) and approx(pixel_unit(), 768 / 1440))

sys.exit(1 if failed else 0)
