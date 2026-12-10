import sys
from lupa import lua51
lua = lua51.LuaRuntime(unpack_returned_tuples=True)
d = sys.argv[1]
lua.execute(open(sys.argv[2], encoding="utf-8").read())
JB = lua.table()
for name in lua.eval("ADDON_FILES").values():
    fn = lua.eval("loadstring")(open(f"{d}/{name}.lua", encoding="utf-8").read(), "@" + name)
    fn("Cassette", JB)
run = lua.execute
steps = [
  ("load + login", '_mock_fire("ADDON_LOADED", "Cassette"); _mock_fire("PLAYER_ENTERING_WORLD", true, false); _mock_timers()'),
  ("frames tick", 'for i = 1, 30 do _mock_update(0.05) end; _mock_timers()'),
  ("record arrives", 'Cassette:ApplyRecord({1, 159, 3, time() % 4096, 1 + 8 + 70 * 16, 0})'),
  ("art shows", 'Cassette:ShowArt(1, {"cv1", "ti1", "ar1"}, {{48, 48}, {400, 19}, {60, 17}})'),
  ("widget ticks + marquee", 'for i = 1, 200 do _mock_update(0.05) end'),
  ("buttons", 'local f = Cassette.widget; f.play.scripts.OnClick(); f.next.scripts.OnClick(); f.prev.scripts.OnClick(); f.volume.scripts.OnMouseWheel(f.volume, 1); f.volume.scripts.OnMouseWheel(f.volume, -1); f.speaker.scripts.OnClick(); f.scripts.OnMouseUp(f, "RightButton"); f.scripts.OnDragStart(); f.scripts.OnDragStop(); _mock_timers()'),
  ("tooltips", 'local f = Cassette.widget; f.play.scripts.OnEnter(f.play); f.play.scripts.OnLeave(f.play)'),
  ("unanswered click: a quiet check first, the song stays", 'for i = 1, 180 do _mock_update(0.05) end; assert(Cassette.state.connected, "warned before checking")'),
  ("...and only if that goes unanswered too, the status", 'for i = 1, 180 do _mock_update(0.05) end; assert(Cassette.state.connected == false, "should notice no answer")'),
  ("the player's shuffle button turns shuffle on and off", 'local before = Cassette.state.shuffle; Cassette.widget.shuffle.scripts.OnClick(); assert(Cassette.state.shuffle ~= before); Cassette.widget.shuffle.scripts.OnClick(); assert(Cassette.state.shuffle == before)'),
  ("nothing playing", 'Cassette:ApplyRecord({0, 0, 0, time() % 4096, 8 + 50 * 16, 0}); assert(Cassette.widget.statusShown)'),
  ("spotify closed", 'Cassette:ApplyRecord({0, 0, 0, time() % 4096, 0, 0})'),
  # the progress bar: 120 units wide from x = 10, at scale 0.64 (the mock's); the song is 159 s
  ("seek: playing again, app 0.3.0", 'Cassette:ApplyRecord({1, 159, 3, time() % 4096, 1 + 8 + 70 * 16, 0}); Cassette:ShowArt(1, {"cv1", "ti1", "ar1"}, {{48, 48}, {400, 19}, {60, 17}}); Cassette.state.appCode = Cassette.SEEKS; assert(Cassette:CanSeek(), "should be seekable")'),
  ("seek: click halfway sends SK 79 and shows it",
   'local sent = {}; local real = Cassette.Command; Cassette.Command = function(self, c, a) sent[#sent + 1] = c .. " " .. (a or "") end; '
   'local b = Cassette.widget.seek; _cursorX = (10 + 60) * 0.64; b.scripts.OnEnter(b); b.scripts.OnMouseDown(b, "LeftButton"); '
   'assert(Cassette.widget.seeking); _mock_update(0.05); assert(Cassette.widget.time.text:find("^1:19"), Cassette.widget.time.text); '
   'b.scripts.OnMouseUp(b, "LeftButton"); b.scripts.OnLeave(b); Cassette.Command = real; '
   'assert(#sent == 1 and sent[1] == "SK 79", sent[1]); assert(math.floor(Cassette.state.position) == 79); assert(not Cassette.widget.seeking)'),
  ("seek: dragged past the end stops a second short",
   'local sent = {}; local real = Cassette.Command; Cassette.Command = function(self, c, a) sent[#sent + 1] = a end; '
   'local b = Cassette.widget.seek; _cursorX = 1000; b.scripts.OnMouseDown(b, "LeftButton"); b.scripts.OnMouseUp(b, "LeftButton"); Cassette.Command = real; '
   'assert(sent[1] == "158", sent[1])'),
  ("seek: app older than 0.3.0 sends nothing, says to update",
   'local sent = {}; local real = Cassette.Command; Cassette.Command = function(self, c, a) sent[#sent + 1] = c end; '
   'Cassette.state.appCode = 2 * 32 + 3; local b = Cassette.widget.seek; b.scripts.OnEnter(b); b.scripts.OnMouseDown(b, "LeftButton"); b.scripts.OnMouseUp(b, "LeftButton"); b.scripts.OnLeave(b); '
   'Cassette.Command = real; Cassette.state.appCode = Cassette.SEEKS; assert(#sent == 0)'),
  ("seek: right-click on the bar opens the options", 'local b = Cassette.widget.seek; b.scripts.OnMouseUp(b, "RightButton")'),
  ("seek: nothing playing, nothing to seek", 'Cassette:ApplyRecord({0, 0, 0, time() % 4096, 8 + 50 * 16, 0}); assert(not Cassette:CanSeek())'),
  # the volume: speaker and number, a slider coming out on hover (slider: 100 units wide from x = 10)
  ("volume: hovering the speaker and number brings out the slider, gone a moment after the mouse leaves",
   'CassetteDB.layout = "bar"; Cassette:ApplyLook(); local f = Cassette.widget; assert(f.popVolume and not f.volPop.shown); '
   'f.volume._over = true; _mock_update(0.05); assert(f.volPop.shown, "no slider"); f.volume._over = false; '
   '_mock_update(0.2); assert(f.volPop.shown, "gone too soon"); _mock_update(0.3); assert(not f.volPop.shown, "stayed")'),
  ("volume: dragging the slider shows the volume as it goes, sends one V when let go, and unmutes",
   "local sent = {}; local real = Cassette.Command; Cassette.Command = function(self, c, a) sent[#sent + 1] = c .. ' ' .. (a or '') end; "
   'local f = Cassette.widget; local sl = f.volPop.slider; Cassette.state.muted = true; '
   '_cursorX = (10 + 25) * 0.64; sl.scripts.OnMouseDown(sl, "LeftButton"); _cursorX = (10 + 40) * 0.64; _mock_update(0.1); '
   'assert(Cassette.state.volume == 40 and f.volText.text == "40%", f.volText.text); assert(#sent == 0, "sent while dragging"); '
   'sl.scripts.OnMouseUp(sl, "LeftButton"); Cassette.Command = real; assert(#sent == 1 and sent[1] == "V 40", sent[1]); '
   'assert(not Cassette.state.muted, "still muted")'),
  ("volume: the wheel moves it 5 a notch, and sends once it rests",
   "local sent = {}; local real = Cassette.Command; Cassette.Command = function(self, c, a) sent[#sent + 1] = c .. ' ' .. (a or '') end; "
   'local f = Cassette.widget; Cassette.state.volume = 40; for i = 1, 3 do f.volume.scripts.OnMouseWheel(f.volume, 1) end; '
   'assert(Cassette.state.volume == 55, Cassette.state.volume); assert(#sent == 0, "sent every notch"); _mock_update(0.5); '
   'Cassette.Command = real; assert(#sent == 1 and sent[1] == "V 55", tostring(sent[1]))'),
  ("volume: the speaker mutes, and shows it crossed",
   'local f = Cassette.widget; f.speaker.scripts.OnClick(); assert(Cassette.state.muted); assert(f.speaker.icon.path:find("muted$"), f.speaker.icon.path); '
   'f.speaker.scripts.OnClick(); assert(f.speaker.icon.path:find("speaker$"))'),
  ("the browser button is a music note", 'assert(Cassette.widget.list.icon.path:find("note$"), Cassette.widget.list.icon.path)'),
  # the compact layout: 50 units closed, 92 open
  ("compact layout: closed, it's the cover, song and artist only",
   'CassetteDB.layout = "peek"; Cassette:ApplyLook(); local f = Cassette.widget; assert(f.h == 50, f.h); '
   'assert(not f.controls.shown and not f.volume.shown and not f.list.shown and not f.volInline.shown, "rows showing"); assert(f.time.shown, "no time beside the artist"); '
   'assert(not f.popVolume, "a pop-out slider as well")'),
  ("compact layout: the mouse on it opens it smoothly, the rows fading in as it grows",
   'local f = Cassette.widget; f._over = true; _mock_update(0.1); assert(f.h > 50 and f.h < 92, "not part-way: " .. f.h); '
   '_mock_update(0.2); assert(f.h == 92, f.h); assert(f.controls.shown and f.controls.alpha == 1 and f.volInline.shown and f.volInline.alpha == 1)'),
  ("compact layout: stays open a moment after the mouse leaves, then closes",
   'local f = Cassette.widget; f._over = false; _mock_update(0.3); assert(f.h == 92, "closed too soon"); _mock_update(0.4); '
   'assert(f.h == 50, f.h); assert(not f.controls.shown)'),
  ("compact layout: stays open while the browser is open",
   'local f = Cassette.widget; f._over = true; _mock_update(0.3); f.list.scripts.OnClick(); assert(Cassette.browser:IsShown(), "no browser"); '
   'f._over = false; _mock_update(1); assert(f.h == 92, f.h); Cassette:ToggleBrowser(); _mock_update(1); assert(f.h == 50, f.h)'),
  ("compact layout: its own slider sets the volume",
   "local sent = {}; local real = Cassette.Command; Cassette.Command = function(self, c, a) sent[#sent + 1] = c .. ' ' .. (a or '') end; "
   'local f = Cassette.widget; f._over = true; _mock_update(0.3); local sl = f.volInline; _cursorX = (10 + 70) * 0.64; '
   'sl.scripts.OnMouseDown(sl, "LeftButton"); sl.scripts.OnMouseUp(sl, "LeftButton"); f._over = false; _mock_update(1); Cassette.Command = real; '
   'assert(sent[1] == "V 70", tostring(sent[1]))'),
  ("stacked and card, straight after the closed compact one: the volume row with its slider, no pop-out",
   'for _, key in ipairs({ "stackedBelow", "stackedAbove", "card" }) do CassetteDB.layout = key; Cassette:ApplyLook(); local f = Cassette.widget; '
   'assert(f.volInline.shown and f.volInline.alpha == 1 and not f.popVolume and f.controls.shown, key .. ": no slider"); assert(f.h == Cassette.LAYOUTS[key].h, key); '
   'f.volume._over = true; _mock_update(0.3); f.volume._over = false; assert(f.h == Cassette.LAYOUTS[key].h and not f.volPop.shown, key .. " moved") end'),
  ("slim: hovering the speaker brings out the slider with the number",
   'CassetteDB.layout = "slim"; Cassette:ApplyLook(); local f = Cassette.widget; Cassette.state.volume = 35; Cassette:RefreshWidget(); '
   'assert(f.popVolume and f.volume.shown and not f.volText.shown); f.volume._over = true; _mock_update(0.05); f.volume._over = false; '
   'assert(f.volPop.shown and f.volPop.text.shown and f.volPop.text.text == "35%", tostring(f.volPop.text.text)); _mock_update(1); assert(not f.volPop.shown)'),
  ("...and in the bar, the number stays beside the speaker, not in the slider",
   'CassetteDB.layout = "bar"; Cassette:ApplyLook(); local f = Cassette.widget; assert(f.volText.shown); f.volume._over = true; _mock_update(0.05); f.volume._over = false; '
   'assert(f.volPop.shown and not f.volPop.text.shown); _mock_update(1)'),
  ("another layout brings the rows back",
   'CassetteDB.layout = "bar"; Cassette:ApplyLook(); local f = Cassette.widget; assert(f.h == 48 and f.controls.shown and f.controls.alpha == 1 and f.volume.shown); '
   'assert(not f.volInline.shown)'),
  ("stacked, card and compact: shuffle at the left edge, the note at the right, the same distance in; the bar and slim keep it in the group",
   'local f = Cassette.widget; for _, key in ipairs({ "stackedBelow", "stackedAbove", "card", "peek" }) do CassetteDB.layout = key; Cassette:ApplyLook(); '
   'local a, n = f.shuffle.anchor, f.list.anchor; assert(a[1] == "LEFT" and a[2] == f and a[3] == "TOPLEFT" and a[4] == 9, key); assert(n[1] == "RIGHT" and n[2] == f and n[3] == "TOPRIGHT" and n[4] == -9 and n[5] == a[5], key .. ": note") end; '
   'assert(f.prev.anchor[2] == f.controls and f.play.anchor[2] == f.prev and f.next.anchor[2] == f.play, "previous, play and next must stay in the group, not follow shuffle"); '
   'for _, key in ipairs({ "bar", "slim" }) do CassetteDB.layout = key; Cassette:ApplyLook(); '
   'local a = f.shuffle.anchor; assert(a[1] == "LEFT" and a[2] == f.controls and a[4] == 0, key) end'),
  # the mock's ppu is 1.2 (scale 0.64 on 1440 lines): card's 188-unit cover wants about 225 pixels
  ("card with the bar's small cover: the plain tile, not a stretched blur, until the sharp one comes",
   'Cassette:ApplyRecord({1, 159, 3, time() % 4096, 1 + 8 + 70 * 16, 0}); _mock_update(3); CassetteDB.layout = "bar"; Cassette:ApplyLook(); Cassette:ShowArt(1, {"cv1", "ti1", "ar1"}, {{48, 48}, {400, 19}, {60, 17}}); local f = Cassette.widget; '
   'assert(not f.coverHeld, "held in bar"); f.cover.color = nil; CassetteDB.layout = "card"; Cassette:ApplyLook(); '
   'assert(f.coverHeld, "held: px " .. tostring(f.coverPx) .. " ppu " .. Cassette:PPU100() .. " art " .. tostring(Cassette.state.art)); assert(f.cover.color, "no tile"); f.cover.path = nil; '
   'Cassette:ShowArt(1, {"cv9", "ti9", "ar9"}, {{226, 226}, {400, 19}, {60, 17}}); assert(not f.coverHeld and f.cover.path == "cv9"); '
   '_mock_update(6); assert(f.cover.path == "cv9", "the old timer put the small one back: " .. tostring(f.cover.path))'),
  ("...and if no sharp one comes, the small one is back after 5 s",
   'CassetteDB.layout = "bar"; Cassette:ApplyLook(); Cassette:ShowArt(1, {"cv1", "ti1", "ar1"}, {{48, 48}, {400, 19}, {60, 17}}); local f = Cassette.widget; '
   'CassetteDB.layout = "card"; Cassette:ApplyLook(); assert(f.coverHeld); f.cover.path = nil; _mock_update(4); assert(f.coverHeld); '
   '_mock_update(1.5); assert(not f.coverHeld and f.cover.path == "cv1")'),
  ("...or straight away on going back to a small layout",
   'local f = Cassette.widget; CassetteDB.layout = "card"; Cassette:ApplyLook(); _mock_update(6); assert(not f.coverHeld, "the 5 s are up: shown"); '
   'CassetteDB.layout = "bar"; Cassette:ApplyLook(); Cassette:ShowArt(1, {"cv1", "ti1", "ar1"}, {{48, 48}, {400, 19}, {60, 17}}); '
   'CassetteDB.layout = "card"; Cassette:ApplyLook(); assert(f.coverHeld); f.cover.path = nil; '
   'CassetteDB.layout = "stackedBelow"; Cassette:ApplyLook(); assert(not f.coverHeld and f.cover.path == "cv1")'),
  # the heart (Spotify's Liked Songs): the art number carries it, + 1024 x (0 don't know, 1 no, 2 liked)
  ("heart: a liked song shows a filled heart at the title's end in the stacked layouts",
   'Cassette.state.appCode = Cassette.LIKES; CassetteDB.musicApp = "spotify"; '
   'Cassette:ApplyRecord({1 + 2 * 1024, 159, 3, time() % 4096, 1 + 8 + 70 * 16 + 2048, 0}); Cassette:ShowArt(1, {"cv1", "ti1", "ar1"}, {{48, 48}, {400, 19}, {60, 17}}); '
   'assert(Cassette.state.art == 1 and Cassette.state.like == 2, "art " .. Cassette.state.art .. " like " .. Cassette.state.like); '
   'for _, key in ipairs({ "stackedBelow", "stackedAbove", "card", "peek" }) do CassetteDB.layout = key; Cassette:ApplyLook(); local f = Cassette.widget; '
   'assert(f.like.shown, key .. ": no heart"); assert(f.like.icon.path:find("liked$"), key .. ": " .. tostring(f.like.icon.path)); assert(f.like.alpha == 1, key); '
   'assert(math.abs(f.title.w - (f.titleW - 18)) < 0.01, key .. ": title keeps its width " .. f.title.w) end'),
  ("heart: none in the bar and slim layouts (the title keeps its width)",
   'for _, key in ipairs({ "bar", "slim" }) do CassetteDB.layout = key; Cassette:ApplyLook(); local f = Cassette.widget; assert(not f.like.shown, key); assert(f.title.w == f.titleW, key) end'),
  ("heart: click unlikes at once (LK 0); a record already on its way doesn't undo it; the app's answer does",
   'CassetteDB.layout = "stackedBelow"; Cassette:ApplyLook(); local f = Cassette.widget; '
   'local sent = {}; local real = Cassette.Command; Cassette.Command = function(self, c, a) sent[#sent + 1] = c .. " " .. tostring(a) end; '
   'f.like.scripts.OnClick(); Cassette.Command = real; assert(sent[1] == "LK 0", sent[1]); assert(Cassette.state.like == 1); assert(f.like.icon.path:find("heart$")); '
   'Cassette:ApplyRecord({1 + 2 * 1024, 159, 4, time() % 4096, 1 + 8 + 70 * 16 + 2048, 0}); assert(Cassette.state.like == 1, "a stale record undid the click"); '
   'Cassette:ApplyRecord({1 + 1 * 1024, 159, 5, time() % 4096, 1 + 8 + 70 * 16 + 2048, 0}); assert(Cassette.state.like == 1 and not Cassette.state.likeHeld); '
   'Cassette:ApplyRecord({1 + 2 * 1024, 159, 6, time() % 4096, 1 + 8 + 70 * 16 + 2048, 0}); assert(Cassette.state.like == 2, "liked in Spotify: shows")'),
  ("heart: a new song drops the held click", 'Cassette.state.like, Cassette.state.likeHeld = 1, GetTime() + 5; '
   'Cassette:ApplyRecord({2 + 0 * 1024, 200, 0, time() % 4096, 1 + 8 + 70 * 16 + 2048, 0}); assert(Cassette.state.like == 0 and not Cassette.state.likeHeld); '
   'assert(Cassette.widget.like.alpha < 1, "faint while the app checks")'),
  ("heart: not known yet, a click asks the app to swap (LK with nothing)",
   'local sent = {}; local real = Cassette.Command; Cassette.Command = function(self, c, a) sent[#sent + 1] = c .. " " .. tostring(a) end; '
   'Cassette.widget.like.scripts.OnClick(); Cassette.Command = real; assert(sent[1] == "LK nil", sent[1])'),
  ("heart: Spotify not connected: faint, says why, sends nothing",
   'Cassette:ApplyRecord({2 + 1 * 1024, 200, 1, time() % 4096, 1 + 8 + 70 * 16, 0}); local f = Cassette.widget; assert(f.like.shown and f.like.alpha < 1); '
   'local sent = {}; local real = Cassette.Command; Cassette.Command = function(self, c, a) sent[#sent + 1] = c end; f.like.scripts.OnClick(); Cassette.Command = real; '
   'assert(#sent == 0); assert(Cassette:LikeBlocked():find("Connect Spotify"))'),
  ("heart: an app before 0.3.1: says to update",
   'Cassette:ApplyRecord({2 + 1 * 1024, 200, 2, time() % 4096, 1 + 8 + 70 * 16 + 2048, 0}); Cassette.state.appCode = 3 * 32; '
   'assert(Cassette:LikeBlocked():find("Update")); Cassette.state.appCode = Cassette.LIKES; assert(Cassette:LikeBlocked() == nil)'),
  ("heart: Spotify names no song (paused): faint, says to press play, sends nothing; playing brings it back",
   'Cassette:ApplyRecord({2 + 3 * 1024, 200, 3, time() % 4096, 8 + 70 * 16 + 2048, 0}); local f = Cassette.widget; '
   'assert(Cassette.state.art == 2 and Cassette.state.like == 3); assert(f.like.shown and f.like.alpha < 1); '
   'assert(f.like.icon.path:find("heart$")); assert(Cassette:LikeBlocked():find("press play")); '
   'local sent = {}; local real = Cassette.Command; Cassette.Command = function(self, c, a) sent[#sent + 1] = c end; f.like.scripts.OnClick(); '
   'SlashCmdList.CASSETTE("like"); Cassette.Command = real; assert(#sent == 0, table.concat(sent, ",")); '
   'Cassette:ApplyRecord({2 + 2 * 1024, 200, 4, time() % 4096, 1 + 8 + 70 * 16 + 2048, 0}); assert(Cassette.state.like == 2 and Cassette:LikeBlocked() == nil and f.like.alpha == 1)'),
  ("heart: not for YouTube Music", 'CassetteDB.musicApp = "youtube"; Cassette:RefreshWidget(); assert(not Cassette.widget.like.shown); CassetteDB.musicApp = "spotify"; Cassette:RefreshWidget(); assert(Cassette.widget.like.shown)'),
  ("heart: the option hides it (and gives the title its room back); /tape like still works",
   'CassetteDB.showLike = false; Cassette:RefreshWidget(); local f = Cassette.widget; assert(not f.like.shown); assert(f.title.w == f.titleW); '
   'CassetteDB.showLike = true; Cassette:RefreshWidget(); assert(f.like.shown)'),
  ("equalizer: the option swaps the cover for bars in the accent colour",
   'local f = Cassette.widget; assert(f.cover.shown ~= false and not f.eq.shown); CassetteDB.coverEq = true; Cassette:RefreshWidget(); '
   'assert(f.eq.shown and f.cover.shown == false); assert(f.eq.n == 5, f.eq.n); '
   'local r, g, b = Cassette:Accent(); local c = f.eq.bars[1].color or {}; assert(c[1] == r and c[2] == g, tostring(c[1]))'),
  ("equalizer: dances while playing, settles low when paused",
   'local f = Cassette.widget; Cassette.state.playing = true; local seen = {}; '
   'for i = 1, 40 do _mock_update(0.05); seen[math.floor(f.eq.bars[3].h)] = true end; local n = 0; for _ in pairs(seen) do n = n + 1 end; assert(n >= 4, "barely moved: " .. n); '
   'Cassette.state.playing = false; for i = 1, 40 do _mock_update(0.05) end; for i = 1, 5 do assert(f.eq.bars[i].h <= 3, i .. ": " .. f.eq.bars[i].h) end'),
  ("equalizer: 9 bars in the card's big square, 4 in slim's; off brings the cover back",
   'CassetteDB.layout = "card"; Cassette:ApplyLook(); local f = Cassette.widget; assert(f.eq.n == 9 and f.eq.bars[9].shown); '
   'CassetteDB.layout = "slim"; Cassette:ApplyLook(); assert(f.eq.n == 4 and not f.eq.bars[5].shown); '
   'CassetteDB.coverEq = false; CassetteDB.layout = "stackedBelow"; Cassette:ApplyLook(); assert(f.cover.shown and not f.eq.shown); assert(not f.eqFailed)'),
  ("/tape like and /tape unlike send LK 1 and LK 0",
   'local sent = {}; local real = Cassette.Command; Cassette.Command = function(self, c, a) sent[#sent + 1] = c .. " " .. tostring(a) end; '
   'SlashCmdList.CASSETTE("like"); SlashCmdList.CASSETTE("unlike"); Cassette.Command = real; assert(sent[1] == "LK 1" and sent[2] == "LK 0", table.concat(sent, ","))'),
  ("slash commands", 'for _, c in ipairs({"", "", "lock", "unlock", "scale 1.3", "reset", "status", "help"}) do SlashCmdList.CASSETTE(c) end'),
  ("logout", '_mock_fire("PLAYER_LOGOUT"); assert(CassetteDB.cursors.mail >= 0)'),
  ("display change", '_mock_fire("UI_SCALE_CHANGED"); _mock_timers()'),
]
ok = True
for label, code in steps:
    try:
        run(code)
        print("OK  ", label)
    except Exception as e:
        ok = False
        print("FAIL", label, "->", str(e).splitlines()[0])
for line in lua.eval("printed").values():
    print("   chat:", line)
sys.exit(0 if ok else 1)
