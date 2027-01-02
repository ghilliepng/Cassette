"""The whole addon on each client: WoW Forever, Classic Era, TBC Anniversary, MoP Classic and
retail, with what each has and lacks (from Blizzard's UI source and game data: the builds below),
and on a bare client without anything optional. Loads, logs in, opens every window in every
theme and layout, and checks the wording that differs outside Forever.
Usage: python test_clients.py <addon dir> <wowmock.lua>"""
import sys

from lupa import lua51

ADDON_DIR, MOCK = sys.argv[1], sys.argv[2]

# What the audit found on all five (1.60.1, 1.15.9, 2.5.6, 5.5.4, 12.1.7): the game's frame
# layouts (the dark tooltip one only on Forever and retail), the atlases Cassette names (none has
# the slider's middle without its leading underscore), the colour picker, Settings and bindings.
MODERN = r'''
NineSliceUtil = {
  GetLayout = function(name) if LAYOUTS_HERE[name] then return { name = name } end end,
  ApplyLayout = function(c)
    for _, p in ipairs({ "TopLeftCorner", "TopRightCorner", "BottomLeftCorner", "BottomRightCorner",
                         "TopEdge", "BottomEdge", "LeftEdge", "RightEdge" }) do
      rawset(c, p, rawget(c, p) or c:CreateTexture())
    end
  end,
}
LAYOUTS_HERE = { ButtonFrameTemplateNoPortrait = true, TooltipDefaultLayout = true, Dialog = true }
C_Texture = { GetAtlasInfo = function(name) if name ~= "Minimal_SliderBar_Middle" then return { file = 1 } end end }
function CreateColor(r, g, b, a) return { r = r, g = g, b = b, a = a } end
Settings = { RegisterCanvasLayoutCategory = function(panel) SETTINGS_PANEL = panel return {} end,
             RegisterAddOnCategory = function() end }
SettingsPanel = CreateFrame("Frame")
function HideUIPanel(f) f:Hide() end
ColorPickerFrame = { SetupColorPickerAndShow = function(self, info) self.info = info; info.swatchFunc() end,
                     GetColorRGB = function() return 0.5, 0.25, 1 end }
function hooksecurefunc() end
function SetUIVisibility(v) if v then UIParent:Show() else UIParent:Hide() end end
GameFontNormal = { GetFont = function() return "Fonts\\FRIZQT__.TTF" end }
Minimap = CreateFrame("Frame", "Minimap")
'''


def client(project, camelot, toc, dark=False, talking_heads=False):
    lines = [MODERN, f"function GetBuildInfo() return 'v', 'b', 'd', {toc} end"]
    lines.append(f"WOW_PROJECT_ID = {project}")
    if camelot:
        lines.append("WOW_PROJECT_CAMELOT = 18")
    if dark:
        lines.append("LAYOUTS_HERE.TooltipDefaultDarkLayout = true; LAYOUTS_HERE.PortraitFrameTemplate = true")
    lines.append("CinematicFrame = CreateFrame('Frame', 'CinematicFrame', UIParent); CinematicFrame:Hide()")
    lines.append("MovieFrame = CreateFrame('Frame', 'MovieFrame', UIParent); MovieFrame:Hide()")
    lines.append("function InCinematic() return false end")
    if talking_heads:
        lines.append("C_TalkingHead = { GetCurrentLineInfo = function() return nil end }")
        lines.append("TalkingHeadFrame = CreateFrame('Frame', 'TalkingHeadFrame', UIParent); TalkingHeadFrame:Hide()")
        lines.append("C_EventUtils = { IsEventValid = function() return true end }")
        lines.append("function IsInCinematicScene() return false end")
    else:
        lines.append("C_EventUtils = { IsEventValid = function(ev) return ev ~= 'TALKINGHEAD_REQUESTED' and ev ~= 'TALKINGHEAD_CLOSE' end }")
    return "\n".join(lines)


BARE = "InCombatLockdown, IsMetaKeyDown, GetBindingText, GetBindingAction, SaveBindings, GetCurrentBindingSet = nil, nil, nil, nil, nil, nil; CreateFont = nil"

CLIENTS = [   # name, set-up, is it WoW Forever, has Talking Heads
    ("WoW Forever 1.60.1", client(18, True, 16001, dark=True), True, False),
    ("Classic Era 1.15.9", client(2, False, 11509), False, False),
    ("TBC Anniversary 2.5.6", client(5, False, 20506), False, False),
    ("MoP Classic 5.5.4", client(19, False, 50504), False, False),
    ("retail 12.1.7", client(1, False, 120107, dark=True, talking_heads=True), False, True),
    ("WoW Forever without the project constant", "function GetBuildInfo() return 'v', 'b', 'd', 16001 end", True, False),
    ("another client without the project constant", "function GetBuildInfo() return 'v', 'b', 'd', 120107 end", False, False),
    ("a bare client (nothing optional)", BARE, False, False),
]

COMMON = r'''
local function walk()
  -- every window, in every theme and layout, with its buttons' hover and paint
  for _, theme in ipairs(Cassette.UI.THEME_ORDER) do
    CassetteDB.theme = theme
    for _, layout in ipairs(Cassette.LAYOUT_ORDER) do CassetteDB.layout = layout; Cassette:ApplyLook(); _mock_update(0.1) end
    Cassette.UI.RefreshAll()
  end
end
_mock_fire("ADDON_LOADED", "Cassette"); _mock_fire("PLAYER_ENTERING_WORLD", true, false); _mock_fire("PLAYER_LOGIN")
_mock_update(3)
walk()
assert(Cassette.isForever == FOREVER, "isForever " .. tostring(Cassette.isForever))
assert(Cassette:HasTalkingHeads() == HAS_TH, "HasTalkingHeads " .. tostring(Cassette:HasTalkingHeads()))

local function needs(text, where)
  assert(text, where .. ": no text")
  local found = text:find("0.4.0", 1, true) ~= nil
  assert(found == not FOREVER, where .. ": " .. text)
end

-- the app not answering yet (15 s after login): the status, setup window, options and browser
CassetteDB.layout = "bar"; Cassette:ApplyLook()
_mock_update(16)
local w = Cassette.widget
assert(w.status.text == "Start the Cassette companion", w.status.text)
needs(w.sub.text, "status")
if FOREVER then assert(w.sub.text == "then /reload if WoW was already open", w.sub.text) end
Cassette:ShowSetup(); Cassette:RefreshSetup()
needs(Cassette.setup.companionText.text, "setup")
Cassette:ToggleOptions(); Cassette:RefreshOptionsStatus()
needs(Cassette.options.spotifyStatus.text, "options")
Cassette:ToggleBrowser()
needs(Cassette.browser.msg.text, "browser")
SlashCmdList.CASSETTE("status")
needs(table.concat(printed, " "), "/tape status")
walk()

-- the app answers
local function record() Cassette:ApplyRecord({ 1 + 1024, 200, 10, time() % 4096, 1 + 8 + 50 * 16 + 2048, 0 }) end
record(); Cassette:ShowArt(1, { "cv1", "ti1", "ar1" }, { { 48, 48 }, { 400, 19 }, { 60, 17 } })
assert(not w.statusShown)
Cassette:RefreshSetup(); assert(not Cassette.setup.companionText.text:find("0.4.0", 1, true))
CassetteDB.coverEq = true; Cassette:RefreshWidget(); _mock_update(0.5); CassetteDB.coverEq = false

-- it stops answering
Cassette.state.connected = false; Cassette:RefreshWidget()
assert(w.status.text == "Companion isn't answering", w.status.text)
needs(w.sub.text, "status after")
if FOREVER then assert(w.sub.text == "Is the Cassette companion still running?", w.sub.text) end
record()

-- the other windows, the swatch (it opens the colour picker), the minimap button and Settings' page
Cassette:ShowNews(); walk()
Cassette.state.appNewest, Cassette.state.appVersion, CassetteDB.appOffered = "0.4.1", "0.4.0", nil
Cassette.news:Hide(); Cassette.setup:Hide(); Cassette:OfferAppUpdate(); assert(CassetteAppUpdate.shown)
Cassette:ShowKeybinds()
local r = Cassette.keybinds.rows[1].button
r.scripts.OnClick(r, "LeftButton")
local c = Cassette.keybinds.capture
assert(c.shown); c.scripts.OnKeyDown(c, "Q"); assert(not c.shown and GetBindingKey("CASSETTE_PLAYPAUSE") == "Q")
r.scripts.OnClick(r, "RightButton"); assert(not GetBindingKey("CASSETTE_PLAYPAUSE"))
walk()
for _, f in ipairs(_mock_frames()) do
  if f.fill and f.edge and f.scripts.OnClick then SWATCH = f end   -- (UI.Swatch)
end
assert(SWATCH, "no colour swatch"); SWATCH.scripts.OnClick(SWATCH)
if ColorPickerFrame then assert(CassetteDB.accent == "custom" and CassetteDB.accentColor[3] == 1) end
for _, f in ipairs(_mock_frames()) do
  if f.scripts.OnEnter then f.scripts.OnEnter(f); f.scripts.OnLeave(f) end
  if f.scripts.OnUpdate then f.scripts.OnUpdate(f, 0.05) end
end
if CassetteMinimapButton then CassetteMinimapButton.scripts.OnClick(CassetteMinimapButton, "RightButton") end
if Cassette_OnAddonCompartmentClick then Cassette_OnAddonCompartmentClick("Cassette", "LeftButton") end
CassetteDB.shown = true; Cassette.state.connected = true; Cassette:Showcase(); _mock_update(150); assert(not Cassette.showcasing)
_mock_fire("UI_SCALE_CHANGED"); _mock_fire("PLAYER_LOGOUT"); _mock_update(3)
for _, line in ipairs(printed) do assert(not line:find("error"), line) end
assert(not w.hoverFailed and not w.eqFailed)
assert((Cassette.stats.errors or 0) == 0, table.concat(Cassette.debugLog, "\n"))
'''

ok = True
for name, setup, forever, has_th in CLIENTS:
    try:
        lua = lua51.LuaRuntime(unpack_returned_tuples=True)
        lua.execute(open(MOCK, encoding="utf-8").read())
        lua.execute(setup)
        lua.execute("CassetteDB = { setupDone = true, newsSeen = '0.4.0', shown = true }; FOREVER = "
                    + ("true" if forever else "false") + "; HAS_TH = " + ("true" if has_th else "false"))
        JB = lua.table()
        for file in lua.eval("ADDON_FILES").values():
            lua.eval("loadstring")(open(f"{ADDON_DIR}/{file}.lua", encoding="utf-8").read(), "@" + file)("Cassette", JB)
        lua.execute(COMMON)
        print("OK  ", name)
    except Exception as e:
        ok = False
        print("FAIL", name, "->", str(e).splitlines()[0])
sys.exit(0 if ok else 1)
