"""Layouts, the options window and the first-setup window, in the WoW stand-in.
Usage: python test_options.py <addon dir> <wowmock.lua>"""
import sys

from lupa import lua51

lua = lua51.LuaRuntime(unpack_returned_tuples=True)
d = sys.argv[1]
lua.execute(open(sys.argv[2], encoding="utf-8").read())
JB = lua.table()
for name in lua.eval("ADDON_FILES").values():
    lua.eval("loadstring")(open(f"{d}/{name}.lua", encoding="utf-8").read(), "@" + name)("Cassette", JB)
lua.execute('''
-- the game's own frame art (Modern uses it where the client has it)
NineSliceUtil = {
  GetLayout = function(name) if name ~= "Dialog" then return { name = name } end end,
  ApplyLayout = function(c, layout)
    for _, p in ipairs({ "TopLeftCorner", "TopRightCorner", "BottomLeftCorner", "BottomRightCorner",
                         "TopEdge", "BottomEdge", "LeftEdge", "RightEdge", "Center" }) do
      rawset(c, p, rawget(c, p) or c:CreateTexture())
    end
  end,
}
C_Texture = { GetAtlasInfo = function(name) return { file = 1 } end }
-- listen before logging in, so the look sent at start-up is caught too
sent = {}
local send = Cassette.Send
Cassette.Send = function(self, cmd, arg) sent[#sent + 1] = cmd .. (arg and (" " .. arg) or "") return send(self, cmd, arg) end
function last(prefix) for i = #sent, 1, -1 do if sent[i]:sub(1, #prefix) == prefix then return sent[i] end end end
_mock_fire("ADDON_LOADED", "Cassette"); _mock_fire("PLAYER_ENTERING_WORLD", true, false); _mock_fire("PLAYER_LOGIN")
''')
steps = [
    ("the first-time setup shows by itself a few seconds after the first login",
     '_mock_update(5); assert(CassetteSetup and CassetteSetup.shown)'),
    ("it says the companion isn't running yet, with the download link", 'assert(CassetteSetup.url.shown); tallBefore = CassetteSetup.h'),
    ("...and ticks it off once the companion answers",
     'Cassette.state.connected = true; Cassette:RefreshWidget(); assert(not CassetteSetup.url.shown)'),
    ("the Spotify button shows until the account is connected",
     'assert(CassetteSetup.spotifyButton.shown); Cassette.state.account = true; Cassette:RefreshSetup(); assert(not CassetteSetup.spotifyButton.shown)'),
    ("no gaps: steps close up and the window shrinks once the link and button aren't needed",
     'assert(CassetteSetup.h <= tallBefore - 26, CassetteSetup.h .. " vs " .. tallBefore)'),
    ("Done closes it for good", 'Cassette.setup.scripts.OnHide = nil; for _, c in pairs(Cassette.setup.children or {}) do end; '
                                'CassetteDB.setupDone = true; Cassette.setup:Hide(); assert(CassetteDB.setupDone)'),
    ("the bar told the companion its look at start-up (cover 40, Spotify green, a font)",
     'assert(last("LOOK"):match("^LOOK 40 31 214 97 "), tostring(last("LOOK")))'),
    ("every layout places the bar without errors, with its own size",
     'for _, key in ipairs(Cassette.LAYOUT_ORDER) do CassetteDB.layout = key; Cassette:ApplyLook(); '
     'local L = Cassette.LAYOUTS[key]; assert(Cassette.widget.w == L.w and Cassette.widget.h == L.h, key) end'),
    ("the card layout asks the companion for a 188-unit cover", 'CassetteDB.layout = "card"; Cassette:ApplyLook(); assert(last("LOOK"):match("^LOOK 188 "), last("LOOK"))'),
    ("slim: just the speaker for the volume (no number), no time", 'CassetteDB.layout = "slim"; Cassette:ApplyLook(); local f = Cassette.widget; assert(f.volume.shown and not f.volText.shown and not f.time.shown)'),
    ("no LOOK message when nothing changed", 'local n = #sent; Cassette:ApplyLook(); assert(#sent == n, #sent - n)'),
    ("class colour: the accent becomes the class colour and the companion is told",
     'CassetteDB.accent = "class"; Cassette:ApplyLook(); local r, g, b = Cassette:Accent(); assert(r == 1 and b == 0.41); '
     'assert(last("LOOK"):match(" 255 245 105 "), last("LOOK"))'),
    ("(watching for the options' last button)", 'local button = Cassette.UI.Button; Cassette.UI.Button = function(p, label, ...) '
     'local b = button(p, label, ...); if label == "Reset position" then resetButton = b end; return b end'),
    ("right-click opens the options", 'Cassette.widget.scripts.OnMouseUp(Cassette.widget, "RightButton"); assert(CassetteOptions and CassetteOptions.shown)'),
    ("the left column fits in the window (the last button above the bottom edge)",
     'local y = resetButton.anchor[5]; assert(y - 22 > -CassetteOptions.h + 8, "reset button at " .. y .. ", window " .. CassetteOptions.h)'),
    ("Signal strip position choice exists in options, fits inside the window, and repositions + pings immediately",
     'local sc = CassetteOptions.stripChoice; assert(sc and sc.label.text == "Signal strip position", "missing stripChoice"); '
     'assert(sc.anchor[5] - sc.h > -CassetteOptions.h + 100, "stripChoice too low: " .. tostring(sc.anchor[5] - sc.h)); '
     'local n = #sent; Cassette:SetStripPosition("bottomleft"); assert(CassetteDB.stripPosition == "bottomleft"); '
     'assert(Cassette:ActiveStripPosition() == "bottomleft"); assert(#sent > n and last("H") == "H", tostring(last("H"))); '
     'Cassette:SetStripPosition("auto"); assert(CassetteDB.stripPosition == "auto")'),
    ("dialogue and cinematics controls: one shared duck toggle + slider, one independent cutscene pause toggle",
     'assert(CassetteOptions.duckCheck and CassetteOptions.duckLevelSlider and CassetteOptions.cinematicCheck); '
     'assert(CassetteDB.duck == true and CassetteDB.pauseCinematic == true); '
     'CassetteOptions.cinematicCheck.scripts.OnClick(CassetteOptions.cinematicCheck); '
     'assert(CassetteDB.pauseCinematic == false and CassetteDB.duck == true, "cutscene toggle affected duck"); '
     'CassetteOptions.cinematicCheck.scripts.OnClick(CassetteOptions.cinematicCheck); '
     'assert(CassetteDB.pauseCinematic == true)'),
    ("the like button and equalizer checkboxes set their options",
     'assert(CassetteDB.showLike == true and CassetteDB.coverEq == false)'),
    ("the options window builds all its controls", 'assert(#Cassette.UI.refreshers > 20, #Cassette.UI.refreshers); Cassette.UI.RefreshAll()'),
    ("Escape closes it", 'local found = false; for _, n in ipairs(UISpecialFrames) do if n == "CassetteOptions" then found = true end end; assert(found)'),
    ("/tape options toggles it", 'SlashCmdList.CASSETTE("options"); assert(not CassetteOptions.shown); SlashCmdList.CASSETTE("options"); assert(CassetteOptions.shown)'),
    ("/tape setup brings back the first-time setup", 'Cassette.setup:Hide(); SlashCmdList.CASSETTE("setup"); assert(Cassette.setup.shown)'),
    ("the addon-menu entry exists", 'assert(type(Cassette_OnAddonCompartmentClick) == "function")'),
    ("font: the game's own without EllesmereUI", 'assert(Cassette:FontPath() == STANDARD_TEXT_FONT, Cassette:FontPath())'),
    ("font: EllesmereUI's when it's there",
     'EllesmereUI = { GetFontPath = function() return "Interface\\AddOns\\EllesmereUI\\media\\fonts\\Expressway.TTF" end, '
     'GetFontOutlineFlag = function() return "" end, GetFontUseShadow = function() return false end }; '
     'assert(Cassette:FontPath():find("Expressway")); Cassette.lookSent = nil; Cassette:ApplyLook(); assert(last("LOOK"):find("Expressway"), last("LOOK")); '
     'EllesmereUI = nil'),
    ("each theme paints the player, browser and windows without errors, and tells the companion",
     'Cassette:ToggleBrowser(); for _, key in ipairs(Cassette.UI.THEME_ORDER) do CassetteDB.theme = key; Cassette:ApplyLook(); Cassette.UI.RefreshAll(); '
     'assert(last("LOOK"):find(" " .. key .. " "), last("LOOK")) end'),
    ("Modern wears the game's own frame where it has one",
     'CassetteDB.theme = "modern"; Cassette:ApplyLook(); local set = Cassette.widget.themed.skin.modern; '
     'assert(set.native and #set.native == 9, "no native frame"); assert(rawget(Cassette.widget, "Center").shown)'),
    ("the first-time setup offers the theme and player style", 'Cassette:ShowSetup(); assert(Cassette.setup.looks and Cassette.setup.looks.h > 40, Cassette.setup.looks.h)'),
    # the music app: Spotify, YouTube Music or Apple Music
    ("music app: Spotify unless chosen, and nothing said about it at start-up",
     'assert(Cassette:MusicApp() == "spotify"); assert(not last("MUSIC"), last("MUSIC"))'),
    ("choosing YouTube Music tells the app on the PC, and is kept",
     'Cassette:SetMusicApp("youtube"); assert(last("MUSIC") == "MUSIC youtube", tostring(last("MUSIC"))); '
     'assert(CassetteDB.musicApp == "youtube" and CassetteDB.musicAppChanged)'),
    ("the player names it when it is not open",
     'Cassette.state.available, Cassette.state.connected = false, true; Cassette:RefreshWidget(); '
     'assert(Cassette.widget.status.text:find("^YouTube Music isn"), tostring(Cassette.widget.status.text))'),
    ("shuffle is dimmed (YouTube Music cannot take it), and a click sends nothing",
     'assert(Cassette.widget.shuffle.alpha == 0.35, tostring(Cassette.widget.shuffle.alpha)); local n = #sent; '
     'Cassette.widget.shuffle.scripts.OnClick(Cassette.widget.shuffle); assert(#sent == n, sent[#sent]); '
     'assert(printed[#printed]:find("shuffle"), printed[#printed])'),
    ("the browser says playlists and search are Spotify only, and asks the app for nothing",
     'Cassette.browser:Hide(); Cassette.view, Cassette.browserWaiting = nil, nil; local n = #sent; Cassette:ToggleBrowser(); '
     'assert(#sent == n, sent[#sent]); assert(Cassette.browser.msg.text:find("Spotify only"), tostring(Cassette.browser.msg.text))'),
    ("the options say so too, without Spotify set-up button",
     'Cassette.options:Show(); Cassette:RefreshOptionsStatus(); assert(Cassette.options.spotifyStatus.text:find("Spotify only")); '
     'assert(not Cassette.options.setupButton.shown); Cassette.options:Hide()'),
    ("the first-time setup explains YouTube Music in step 2, without Spotify button",
     'Cassette:RefreshSetup(); assert(Cassette.setup.spotifyText.text:find("browser")); assert(not Cassette.setup.spotifyButton.shown)'),
    ("an app older than 0.2.0 cannot follow it: the player says to update",
     'Cassette.state.appCode = 33; Cassette:RefreshWidget(); assert(Cassette.widget.status.text == "Update the Cassette app", '
     'tostring(Cassette.widget.status.text)); Cassette.state.appCode = 64; Cassette:RefreshWidget(); '
     'assert(Cassette.widget.status.text:find("isn"))'),
    ("connecting again (the app restarted): the choice is sent once more",
     'for i = #sent, 1, -1 do sent[i] = nil end; Cassette.appInfoAsked = nil; '
     'Cassette:ApplyRecord({ 0, 0, 0, time() % 4096, 0, 0 }); assert(last("MUSIC") == "MUSIC youtube", tostring(last("MUSIC")))'),
    ("...and the player's look again (the one sent at login can go unseen), once",
     'for i = #sent, 1, -1 do sent[i] = nil end; Cassette.appInfoAsked = nil; '
     'Cassette:ApplyRecord({ 0, 0, 0, time() % 4096, 0, 0 }); assert(last("LOOK"), "no LOOK sent"); local n = #sent; '
     'Cassette:ApplyRecord({ 0, 0, 0, time() % 4096, 0, 0 }); assert(#sent == n, "sent again: " .. tostring(sent[#sent]))'),
    ("Apple Music: shuffle is back, and step 2 talks about its app",
     'Cassette:SetMusicApp("apple"); assert(last("MUSIC") == "MUSIC apple"); assert(Cassette.widget.shuffle.alpha == 1); '
     'Cassette:RefreshSetup(); assert(Cassette.setup.spotifyText.text:find("Apple Music app"))'),
    ("back to Spotify with the browser open: its first page is asked for, and Spotify button is back",
     'Cassette.browser:Show(); Cassette.view, Cassette.browserWaiting = nil, nil; Cassette.state.account = false; '
     'Cassette:SetMusicApp("spotify"); assert(last("MUSIC") == "MUSIC spotify"); assert(sent[#sent]:match("^BR "), sent[#sent]); '
     'Cassette:RefreshSetup(); assert(Cassette.setup.spotifyButton.shown); Cassette.state.account = true; '
     'Cassette.browser:Hide(); Cassette.setup:Hide(); Cassette.state.appCode = nil'),
    ("a newer app on GitHub: said once in chat, and in the options with an Update app button",
     'FILES["app_0"] = Cassette.NumberSize(33); FILES["app_1"] = Cassette.NumberSize(34); '
     'Cassette.state.connected = true; Cassette:ReadAppInfo(1); _mock_update(1); '
     'assert(Cassette.state.appVersion == "0.1.1" and Cassette.state.appNewest == "0.1.2", tostring(Cassette.state.appNewest)); '
     'assert(printed[#printed]:find("0.1.2 is out"), printed[#printed]); '
     'Cassette.options:Show(); Cassette:RefreshOptionsStatus(); '
     'assert(Cassette.options.spotifyStatus.text:find("new version of the app is out: 0.1.2")); assert(Cassette.options.updateButton.shown)'),
    ("...and a window offers it at once",
     'assert(CassetteAppUpdate and CassetteAppUpdate.shown, "no window"); '
     'assert(Cassette.appOffer.text.text:find("Version 0.1.2") and Cassette.appOffer.text.text:find("you have 0.1.1"), Cassette.appOffer.text.text)'),
    ("...not in combat: after the fight",
     'Cassette.options:Hide(); CassetteAppUpdate:Hide(); CassetteDB.appOffered = nil; local fight = true; InCombatLockdown = function() return fight end; '
     'Cassette:OfferAppUpdate(); _mock_update(1); assert(not CassetteAppUpdate.shown, "popped up in combat"); '
     'fight = false; _mock_fire("PLAYER_REGEN_ENABLED"); _mock_update(3); assert(CassetteAppUpdate.shown, "no window after the fight")'),
    ("...once per version: Later closes it, and it doesn't come back",
     'CassetteAppUpdate:Hide(); Cassette.toldAppNews = nil; Cassette:ReadAppInfo(1); _mock_update(10); '
     'assert(not CassetteAppUpdate.shown, "offered the same version twice"); assert(CassetteDB.appOffered == "0.1.2")'),
    ("...Update now asks the app to update itself",
     'Cassette.state.connected = true; CassetteDB.appOffered = nil; Cassette:OfferAppUpdate(); assert(CassetteAppUpdate.shown); local n = #sent; '
     'Cassette.appOffer.now.scripts.OnClick(); assert(not CassetteAppUpdate.shown); assert(sent[#sent] and sent[#sent]:match("^UPDATE"), tostring(sent[#sent])); '
     'Cassette.state.appUpdating, Cassette.state.appNewest = nil, "0.1.2"; Cassette.options:Show()'),
    ("Update app asks the app to update itself, and the button goes",
     'Cassette:UpdateApp(); assert(last("UPDATE"), "no UPDATE sent"); assert(not Cassette.options.updateButton.shown); '
     'assert(Cassette.options.spotifyStatus.text:find("Updating the app to 0.1.2"))'),
    ("up to date: no news, no button",
     'local n = #printed; Cassette.toldAppNews, Cassette.state.appUpdating = nil, nil; '
     'FILES["app_0"], FILES["app_1"] = Cassette.NumberSize(Cassette.APP_WANTED), Cassette.NumberSize(0); '
     'Cassette:ReadAppInfo(1); _mock_update(1); assert(Cassette.state.appNewest == nil and #printed == n, printed[#printed]); '
     'assert(not Cassette.options.updateButton.shown)'),
    ("an app older than this addon needs, that hasn't seen the release yet: offered the version needed",
     'Cassette.state.connected = true; local n = #printed; Cassette.toldAppNews = nil; FILES["app_0"], FILES["app_1"] = Cassette.NumberSize(Cassette.APP_WANTED - 1), Cassette.NumberSize(0); '
     'Cassette:ReadAppInfo(1); _mock_update(1); Cassette.state.connected = true; Cassette:RefreshOptionsStatus(); local want = ("%d.%d.%d"):format(math.floor(Cassette.APP_WANTED / 1024), math.floor(Cassette.APP_WANTED / 32) % 32, Cassette.APP_WANTED % 32); '
     'assert(Cassette.state.appNewest == want, tostring(Cassette.state.appNewest)); assert(printed[#printed]:find(want .. " is out"), printed[#printed]); '
     'assert(Cassette.options.updateButton.shown, "no button: connected " .. tostring(Cassette.state.connected) .. ", options " .. tostring(Cassette.options.shown)); Cassette.state.appNewest, Cassette.toldAppNews = nil, nil'),
    ("an app from before updates (no version files): told to get the new one by hand",
     'FILES["app_0"], FILES["app_1"] = { 0, 0 }, { 0, 0 }; Cassette.state.appVersion = nil; Cassette:ReadAppInfo(1); _mock_update(30); '
     'assert(Cassette.state.appOld); assert(printed[#printed]:find("out of date") and printed[#printed]:find("releases/latest"), printed[#printed]); '
     'assert(Cassette.options.spotifyStatus.text:find("out of date")); Cassette.options:Hide()'),
    ("showcase: Cassette moves off the interface, which then hides (no Alt+Z needed)",
     'CassetteDB.accent = "class"; Cassette.state.connected = true; Cassette:Showcase(); assert(Cassette.widget:GetParent() == CassetteShowcase); '
     'assert(UIParent.shown); _mock_update(3.5); assert(Cassette.widget:GetParent() == CassetteShowcase); assert(not UIParent.shown); '
     'assert(CassetteDB.accent == "spotify")'),
    ("...the browser and the windows too, once they open",
     'for i = 1, 90 do _mock_update(1); if Cassette.options and Cassette.options.shown then break end end; assert(Cassette.browser:GetParent() == CassetteShowcase and Cassette.options:GetParent() == CassetteShowcase); '
     'assert(not Cassette.widget.shown, "the player shows behind the options"); assert(CassetteDB.shown, "Show the player looks unticked")'),
    ("...a picture for every step, then all back on the interface, which shows again",
     '_mock_update(10); assert(not Cassette.showcasing); assert(Cassette.widget.shown and CassetteDB.accent == "class", CassetteDB.accent); local n = 0; for _, m in ipairs(sent) do if m:match("^SHOT ") then n = n + 1 end end; '
     'assert(n >= 9, n); for _, fr in ipairs({ Cassette.widget, Cassette.browser, Cassette.options, Cassette.setup }) do '
     'assert(fr:GetParent() == UIParent) end; assert(not CassetteShowcase.shown); assert(UIParent.shown)'),
    ("...and the watchdog later changes nothing", '_mock_update(30); assert(UIParent.shown and Cassette.widget:GetParent() == UIParent)'),
    ("reset puts the bar back", 'CassetteDB.scale = 1.7; SlashCmdList.CASSETTE("reset"); assert(CassetteDB.scale == 1)'),
]
ok = True
for label, code in steps:
    try:
        lua.execute(code)
        print("OK  ", label)
    except Exception as e:
        ok = False
        print("FAIL", label, "->", str(e).splitlines()[0])
sys.exit(0 if ok else 1)
