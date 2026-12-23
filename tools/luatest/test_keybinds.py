"""Keybinds: Bindings.xml, the actions it runs, and the Keybinds window, in the WoW stand-in.
Each case starts its own game.
Usage: python test_keybinds.py <addon dir> <wowmock.lua>"""
import re
import sys
import xml.etree.ElementTree as ET

from lupa import lua51

ADDON_DIR, MOCK = sys.argv[1], sys.argv[2]
BINDINGS = [(b.get("name"), b.get("category"), (b.text or "").strip())
            for b in ET.parse(f"{ADDON_DIR}/Bindings.xml").getroot().findall("Binding")]

# name in Bindings.xml -> what one press sends to the app (volume: once it rests)
SENDS = {"PLAYPAUSE": "P", "NEXT": "N", "PREVIOUS": "B", "VOLUMEUP": "V 55", "VOLUMEDOWN": "V 45",
         "MUTE": "M", "SHUFFLE": "S", "LIKE": "LK 1"}

HELPERS = r'''
sent = {}
local command = Cassette.Command
Cassette.Command = function(self, c, a) sent[#sent + 1] = c .. (a and (" " .. a) or "") return command(self, c, a) end
function sends() local s = table.concat(sent, ","); for i = #sent, 1, -1 do sent[i] = nil end return s end
function press(id) XML[id]() end                     -- a key bound to the action: Bindings.xml's code
function win() return Cassette.keybinds end
function row(id) for _, r in ipairs(win().rows) do if r.id == id then return r end end end
function label(id) return row(id).button.text.text end
function click(id, button) local b = row(id).button; b.scripts.OnClick(b, button or "LeftButton") end
function capturing() return win().capture.shown end
function key(k) local c = win().capture; c.scripts.OnKeyDown(c, k); c.scripts.OnKeyUp(c, k) end
function mouse(b) local c = win().capture; c.scripts.OnMouseDown(c, b) end
function wheel(d) local c = win().capture; c.scripts.OnMouseWheel(c, d) end
function note() return win().note.text end
function has(text, part) assert(text and text:find(part, 1, true), ("%q has no %q"):format(tostring(text), part)) end
function keys(id) return table.concat({ GetBindingKey("CASSETTE_" .. id) }, ",") end
-- (as if WoW already had it: not through the addon)
function bound(key, action) SetBinding(key, action) end
function record(flags, like)   -- playing, Spotify open, account connected, volume 50
  Cassette:ApplyRecord({ 1 + (like or 1) * 1024, 200, 10, time() % 4096, flags or (1 + 8 + 50 * 16 + 2048), 0 })
  Cassette.state.appCode = Cassette.LIKES
end
'''


def boot(login=True, before=""):
    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(open(MOCK, encoding="utf-8").read())
    lua.execute('CassetteDB = { setupDone = true, newsSeen = "0.4.0", shown = true }; ' + before)
    JB = lua.table()
    for name in lua.eval("ADDON_FILES").values():
        lua.eval("loadstring")(open(f"{ADDON_DIR}/{name}.lua", encoding="utf-8").read(), "@" + name)("Cassette", JB)
    lua.execute("XML = {}")
    for name, _, code in BINDINGS:
        lua.execute(f'XML["{name.replace("CASSETTE_", "")}"] = function() {code} end')
    if login:
        lua.execute('_mock_fire("ADDON_LOADED", "Cassette"); _mock_fire("PLAYER_ENTERING_WORLD", true, false); '
                    '_mock_fire("PLAYER_LOGIN")')
    lua.execute(HELPERS)
    return lua


ok = True


def case(label, code, **kwargs):
    global ok
    try:
        boot(**kwargs).execute(code)
        print("OK  ", label)
    except Exception as e:
        ok = False
        print("FAIL", label, "->", str(e).splitlines()[0])


def check(label, good, why=""):
    global ok
    ok = ok and good
    print("OK  " if good else "FAIL", label, "" if good else f"-> {why}")


toc = open(f"{ADDON_DIR}/Cassette.toc", encoding="utf-8").read()
files = [line.strip()[:-4] for line in toc.splitlines() if line.strip().endswith(".lua")]
loaded = list(boot(login=False).eval("ADDON_FILES").values())
check("the TOC lists every file the tests load", sorted(files) == sorted(loaded), (files, loaded))
check("Bindings.xml isn't in the TOC (WoW loads it by itself)", "Bindings.xml" not in toc)
check("no default keys, and one Cassette section",
      all(c == "BINDING_HEADER_CASSETTE" for _, c, _ in BINDINGS) and "default=" not in
      open(f"{ADDON_DIR}/Bindings.xml", encoding="utf-8").read(), BINDINGS)
names = [n.replace("CASSETTE_", "") for n, _, _ in BINDINGS]
check("Bindings.xml has the ten actions, each running its own",
      sorted(names) == sorted(list(SENDS) + ["PLAYER", "BROWSER"]) and all(
          re.fullmatch(r'Cassette:RunBinding\("%s"\)' % n.replace("CASSETTE_", ""), c) for n, _, c in BINDINGS), names)

case("every binding has its names, and the window the same list in the same order",
     "assert(BINDING_HEADER_CASSETTE == 'Cassette'); local n = {}; for _, b in ipairs(Cassette.JB or Cassette.BINDINGS) do "
     "assert(_G['BINDING_NAME_CASSETTE_' .. b[1]] == b[2], b[1]); n[#n + 1] = b[1] end; "
     f"assert(table.concat(n, ',') == '{','.join(names)}', table.concat(n, ','))")

case("a key pressed before the player exists does nothing, and no error",
     "for id in pairs(XML) do press(id) end; assert(sends() == '')", login=False)

for name, want in SENDS.items():
    case(f"the {name} key sends {want}",
         f"record(); press('{name}'); _mock_update(0.5); local s = sends(); assert(s == '{want}', s)")

case("the volume keys: 5 a press, one message once they rest",
     "record(); press('VOLUMEUP'); press('VOLUMEUP'); press('VOLUMEUP'); assert(Cassette.state.volume == 65); "
     "assert(sends() == ''); _mock_update(0.5); local s = sends(); assert(s == 'V 65', s)")
case("play / pause shows at once, and again back",
     "record(); press('PLAYPAUSE'); assert(not Cassette.state.playing); press('PLAYPAUSE'); assert(Cassette.state.playing)")
case("mute shows at once", "record(); press('MUTE'); assert(Cassette.state.muted)")
case("shuffle on YouTube Music: says why, sends nothing",
     "record(); CassetteDB.musicApp = 'youtube'; press('SHUFFLE'); assert(sends() == ''); has(printed[#printed], 'shuffle')")
case("like when it can't be: says why, sends nothing",
     "press('LIKE'); assert(sends() == ''); has(printed[#printed], 'Connect Spotify')")
case("show / hide player, and open / close the browser",
     "press('PLAYER'); assert(not Cassette.widget.shown and not CassetteDB.shown); press('PLAYER'); "
     "assert(Cassette.widget.shown); press('BROWSER'); assert(Cassette.browser.shown); press('BROWSER'); "
     "assert(not Cassette.browser.shown)")

case("the buttons and the keys run the same code",
     "record(nil, 1); local f = Cassette.widget; local ran = {} "
     "for _, m in ipairs({ 'PlayPause', 'NextSong', 'PreviousSong', 'ToggleShuffle', 'ToggleMute', 'LikeSong', "
     "'OpenOrCloseBrowser' }) do Cassette[m] = function() ran[#ran + 1] = m end end "
     "for _, b in ipairs({ f.play, f.next, f.prev, f.shuffle, f.speaker, f.like, f.list }) do b.scripts.OnClick(b, 'LeftButton') end "
     "for _, id in ipairs({ 'PLAYPAUSE', 'NEXT', 'PREVIOUS', 'SHUFFLE', 'MUTE', 'LIKE', 'BROWSER' }) do press(id) end "
     "local s = table.concat(ran, ' '); local half = 'PlayPause NextSong PreviousSong ToggleShuffle ToggleMute LikeSong OpenOrCloseBrowser' "
     "assert(s == half .. ' ' .. half, s)")

# the window
case("/tape keybinds opens it: a row per action, nothing set; again closes it",
     "SlashCmdList.CASSETTE('keybinds'); assert(win().shown and #win().rows == 10); "
     "for _, r in ipairs(win().rows) do assert(label(r.id) == 'Not set', label(r.id)) end; "
     "local found = false; for _, n in ipairs(UISpecialFrames) do if n == 'CassetteKeybinds' then found = true end end; "
     "assert(found, 'Escape would not close it'); assert(not capturing()); SlashCmdList.CASSETTE('keys'); assert(not win().shown)")
case("the help names it", "SlashCmdList.CASSETTE('help'); local t = table.concat(printed, ' '); has(t, '/tape keybinds')")

for app in ("spotify", "youtube", "apple"):
    case(f"the options' Keybinds button opens it ({app}); it sits beside Reset position, inside its column",
         f"CassetteDB.musicApp = '{app}'; "
         "local made = {}; local button = Cassette.UI.Button; Cassette.UI.Button = function(p, text, w, ...) "
         "local b = button(p, text, w, ...); made[text] = { b = b, w = w }; return b end; "
         "Cassette:ToggleOptions(); local keys, reset = made['Keybinds...'], made['Reset position']; local a = keys.b.anchor; "
         "assert(a[1] == 'LEFT' and a[2] == reset.b and a[3] == 'RIGHT' and a[4] == 8 and a[5] == 0); "
         "assert(reset.w + 8 + keys.w <= 240, 'wider than the left column'); "
         "keys.b.scripts.OnClick(keys.b, 'LeftButton'); assert(win().shown and not Cassette.options.shown)")

SHOW = "record(); Cassette:ShowKeybinds(); "

case("click, press a key: bound, saved, and the keyboard is let go",
     SHOW + "click('NEXT'); assert(capturing()); assert(label('NEXT') == 'Press a key...'); key('Q'); "
     "assert(keys('NEXT') == 'Q' and label('NEXT') == 'Q'); assert(SAVES == 1); assert(not capturing()); has(note(), 'Next song is now Q')")
case("the modifiers, in WoW's order",
     SHOW + "click('NEXT'); _MODS = { alt = true, ctrl = true, shift = true }; key('E'); assert(keys('NEXT') == 'ALT-CTRL-SHIFT-E', keys('NEXT'))")
case("a modifier alone doesn't bind: it waits for the key",
     SHOW + "click('NEXT'); for _, m in ipairs({ 'LSHIFT', 'RSHIFT', 'LCTRL', 'RCTRL', 'LALT', 'RALT', 'LMETA', 'UNKNOWN' }) do "
     "_MODS = { shift = true }; key(m) end; assert(capturing() and keys('NEXT') == ''); key('F'); assert(keys('NEXT') == 'SHIFT-F')")
case("the middle and side mouse buttons",
     SHOW + "click('NEXT'); mouse('MiddleButton'); click('PREVIOUS'); mouse('Button4'); click('MUTE'); _MODS = { ctrl = true }; mouse('Button5'); "
     "assert(keys('NEXT') == 'BUTTON3' and keys('PREVIOUS') == 'BUTTON4' and keys('MUTE') == 'CTRL-BUTTON5')")
case("the mouse wheel, up and down",
     SHOW + "_MODS = { shift = true }; click('VOLUMEUP'); wheel(1); click('VOLUMEDOWN'); wheel(-1); "
     "assert(keys('VOLUMEUP') == 'SHIFT-MOUSEWHEELUP' and keys('VOLUMEDOWN') == 'SHIFT-MOUSEWHEELDOWN')")
case("Escape cancels, and nothing changes",
     SHOW + "bound('Q', 'CASSETTE_NEXT'); click('NEXT'); key('ESCAPE'); assert(not capturing()); assert(keys('NEXT') == 'Q' and label('NEXT') == 'Q' and SAVES == 0)")
case("a left click elsewhere cancels; on another row it starts that one",
     SHOW + "click('NEXT'); row('MUTE').button._over = true; mouse('LeftButton'); assert(capturing() and label('MUTE') == 'Press a key...' and label('NEXT') == 'Not set'); "
     "row('MUTE').button._over = false; mouse('LeftButton'); assert(not capturing() and keys('MUTE') == '')")
case("right-click clears",
     SHOW + "bound('Q', 'CASSETTE_NEXT'); click('NEXT', 'RightButton'); assert(keys('NEXT') == '' and label('NEXT') == 'Not set' and SAVES == 1)")
case("...while waiting for a key too",
     SHOW + "bound('Q', 'CASSETTE_NEXT'); click('NEXT'); mouse('RightButton'); assert(keys('NEXT') == '' and not capturing())")
case("two keys: both shown; a new one takes the first's place and keeps the second",
     SHOW + "bound('Q', 'CASSETTE_NEXT'); bound('E', 'CASSETTE_NEXT'); assert(label('NEXT') == 'Q, E', label('NEXT')); "
     "click('NEXT'); key('R'); assert(keys('NEXT') == 'R,E', keys('NEXT'))")
case("two keys: a right-click clears the first only, a second one the other",
     SHOW + "bound('Q', 'CASSETTE_NEXT'); bound('E', 'CASSETTE_NEXT'); click('NEXT', 'RightButton'); assert(keys('NEXT') == 'E'); has(note(), 'E still works'); "
     "click('NEXT', 'RightButton'); assert(keys('NEXT') == '')")
case("two long keys don't spill off the button",
     SHOW + "bound('ALT-CTRL-SHIFT-MOUSEWHEELUP', 'CASSETTE_NEXT'); bound('ALT-CTRL-MOUSEWHEELDOWN', 'CASSETTE_NEXT'); "
     "assert(label('NEXT') == 'ALT-CTRL-SHIFT-MOUSEWHEELUP (+1)', label('NEXT'))")
case("pressing a key it's on already changes nothing",
     SHOW + "bound('Q', 'CASSETTE_NEXT'); bound('E', 'CASSETTE_NEXT'); click('NEXT'); key('E'); assert(keys('NEXT') == 'Q,E' and not capturing() and SAVES == 0)")

MOVE = "BINDING_NAME_MOVEFORWARD = 'Move Forward'; bound('W', 'MOVEFORWARD'); "
case("a key in use isn't taken silently: it says what it does, and a second press replaces it",
     SHOW + MOVE + "click('NEXT'); key('W'); assert(capturing() and keys('NEXT') == '' and GetBindingAction('W') == 'MOVEFORWARD'); "
     "has(note(), 'Move Forward'); has(label('NEXT'), 'Replace with W?'); key('W'); "
     "assert(not capturing() and keys('NEXT') == 'W'); has(note(), 'Move Forward has no key now')")
case("...a held key repeating doesn't confirm it",
     SHOW + MOVE + "click('NEXT'); local c = win().capture; c.scripts.OnKeyDown(c, 'W'); c.scripts.OnKeyDown(c, 'W'); c.scripts.OnKeyDown(c, 'W'); "
     "assert(capturing() and GetBindingAction('W') == 'MOVEFORWARD')")
case("...or a click on the button confirms it",
     SHOW + MOVE + "click('NEXT'); key('W'); row('NEXT').button._over = true; mouse('LeftButton'); assert(keys('NEXT') == 'W' and not capturing())")
case("...another key instead: bound if it's free",
     SHOW + MOVE + "click('NEXT'); key('W'); key('Q'); assert(keys('NEXT') == 'Q' and GetBindingAction('W') == 'MOVEFORWARD')")
case("...or Escape leaves it",
     SHOW + MOVE + "click('NEXT'); key('W'); key('ESCAPE'); assert(not capturing() and GetBindingAction('W') == 'MOVEFORWARD' and keys('NEXT') == '')")
case("...a key of another of Cassette's actions is named too",
     SHOW + "bound('Q', 'CASSETTE_MUTE'); click('NEXT'); key('Q'); has(note(), 'Mute / unmute'); key('Q'); assert(keys('NEXT') == 'Q' and keys('MUTE') == '')")
case("...one spin of the wheel doesn't confirm: another spin does",
     SHOW + "BINDING_NAME_CAMERAZOOMIN = 'Camera Zoom In'; bound('MOUSEWHEELUP', 'CAMERAZOOMIN'); click('NEXT'); "
     "for i = 1, 6 do wheel(1); _mock_update(0.1) end; assert(capturing() and keys('NEXT') == ''); has(note(), 'Camera Zoom In'); "
     "_mock_update(0.6); wheel(1); assert(keys('NEXT') == 'MOUSEWHEELUP')")
case("...a taken mouse button asks too",
     SHOW + "bound('BUTTON4', 'TOGGLEAUTORUN'); click('NEXT'); mouse('Button4'); assert(capturing() and keys('NEXT') == ''); mouse('Button4'); assert(keys('NEXT') == 'BUTTON4')")
case("...a spell or macro is named by itself",
     SHOW + "bound('5', 'SPELL Sprint'); click('NEXT'); key('5'); has(note(), 'Sprint')")
case("...a key an addon holds over WoW's bindings asks, and says it may not work",
     SHOW + "OVERRIDE['G'] = 'CLICK SomeButton:LeftButton'; click('NEXT'); key('G'); has(note(), 'a button of another addon'); key('G'); "
     "assert(keys('NEXT') == 'G'); has(note(), 'may not work')")
case("a key WoW won't bind leaves the old one",
     SHOW + "bound('Q', 'CASSETTE_NEXT'); bound('E', 'CASSETTE_NEXT'); FAIL_KEYS['BADKEY'] = true; click('NEXT'); key('BADKEY'); "
     "assert(keys('NEXT') == 'Q,E', keys('NEXT')); has(note(), \"won't bind\")")
case("WoW's own Key Bindings page changing one: the window follows",
     SHOW + "bound('Z', 'CASSETTE_LIKE'); assert(label('LIKE') == 'Z'); bound('Z', nil); assert(label('LIKE') == 'Not set')")

# combat
case("in combat: a click is refused, and nothing is captured or changed",
     SHOW + "bound('Q', 'CASSETTE_NEXT'); _COMBAT = true; click('NEXT'); assert(not capturing()); has(note(), 'combat'); has(printed[#printed], 'combat'); "
     "click('NEXT', 'RightButton'); assert(keys('NEXT') == 'Q' and SAVES == 0); _COMBAT = false; click('NEXT'); assert(capturing())")
case("a fight starting ends a capture, and lets the keyboard go",
     SHOW + "click('NEXT'); _mock_fire('PLAYER_REGEN_DISABLED'); _COMBAT = true; assert(not capturing()); assert(label('NEXT') == 'Not set'); has(note(), 'fight')")
case("...and a key that slips in as it starts changes nothing",
     SHOW + "click('NEXT'); _COMBAT = true; key('Q'); assert(not capturing() and keys('NEXT') == ''); has(note(), 'combat')")

# never leave the keyboard taken
case("closing the window while waiting lets the keyboard go",
     SHOW + "click('NEXT'); win().close.scripts.OnClick(win().close); assert(not capturing() and not Cassette.capture)")
case("...Escape's way of closing it too (UISpecialFrames hides it)",
     SHOW + "click('NEXT'); win():Hide(); assert(not capturing() and not Cassette.capture); win():Show(); assert(not capturing())")
case("...and the interface hiding (Alt+Z): still let go when it comes back",
     SHOW + "click('NEXT'); UIParent:Hide(); assert(not capturing() and not Cassette.capture); UIParent:Show(); assert(not capturing()); assert(label('NEXT') == 'Not set')")
case("...and an error on the way",
     SHOW + "click('NEXT'); Cassette.CaptureInput = function() error('boom') end; key('Q'); assert(not capturing() and not Cassette.capture); has(printed[#printed], 'boom')")
case("...even if ending it errors",
     SHOW + "click('NEXT'); Cassette.EndCapture = function() error('boom') end; key('ESCAPE'); assert(not capturing())")
case("the close button stays above the frame taking the keys",
     SHOW + "assert(win().close.level > win().capture.level)")

# tooltips
case("the player's tooltips show the bound key; a button without a tooltip gets none until bound",
     "local f = Cassette.widget; local said; GameTooltip.SetText = function(_, t) said = t end; "
     "f.play.scripts.OnEnter(f.play); assert(said == nil, said); f.list.scripts.OnEnter(f.list); assert(not said:find('%(')); "
     "bound('Q', 'CASSETTE_PLAYPAUSE'); bound('B', 'CASSETTE_BROWSER'); f.play.scripts.OnEnter(f.play); has(said, 'Play / pause'); has(said, '(Q)'); "
     "f.list.scripts.OnEnter(f.list); has(said, 'playlists'); has(said, '(B)')")

# themes (Modern draws the game's own button over ours: it must pass the right-click on)
for theme in ("classic", "modern", "ellesmere"):
    case(f"{theme}: left-click waits for a key and right-click clears, on every theme's button",
         f"CassetteDB.theme = '{theme}'; Cassette:ApplyLook(); " + SHOW +
         "local b = row('NEXT').button; assert(b.clicks[2] == 'RightButtonUp'); local target = b; "
         "local set = b.themed.skin." + theme + "; if set.native then target = set.native; assert(target.clicks[2] == 'RightButtonUp') end; "
         "bound('Q', 'CASSETTE_NEXT'); target.scripts.OnClick(target, 'RightButton'); assert(keys('NEXT') == ''); "
         "target.scripts.OnClick(target, 'LeftButton'); assert(capturing())")
case("changing theme with the window open repaints it with the keys",
     SHOW + "bound('Q', 'CASSETTE_NEXT'); for _, t in ipairs(Cassette.UI.THEME_ORDER) do CassetteDB.theme = t; Cassette:ApplyLook(); "
     "local set = row('NEXT').button.themed.skin[t]; assert(label('NEXT') == 'Q'); "
     "if set.native then assert(set.native.text == nil or set.native.text == 'Q', set.native.text); assert(set.native.clicks[2] == 'RightButtonUp', t) end end")

sys.exit(0 if ok else 1)
