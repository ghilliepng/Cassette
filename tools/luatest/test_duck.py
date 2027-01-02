"""Dialogue ducking (Spoken + native Talking Heads) and cutscene/movie pause in wowmock.lua.
Usage: python test_duck.py <addon dir> <wowmock.lua>"""
import sys

from lupa import lua51

lua = lua51.LuaRuntime(unpack_returned_tuples=True)
d = sys.argv[1]
lua.execute(open(sys.argv[2], encoding="utf-8").read())
lua.execute('''
SpokenFake = { clip = nil, paused = false, muted = false, cbs = {} }
Spoken = {
  GetNowPlaying = function(self) return SpokenFake.clip end,
  IsPaused = function(self) return SpokenFake.paused end,
  IsMuted = function(self) return SpokenFake.muted end,
  RegisterCallback = function(self, ev, fn) SpokenFake.cbs[#SpokenFake.cbs + 1] = fn end,
}
function fire() for _, fn in ipairs(SpokenFake.cbs) do fn() end end
QUEST = { source = { key = "quests" } }
CHATTER = { source = { key = "chatter" } }
SILENT = { source = { key = "gossip" }, silent = true }
function say(clip) SpokenFake.clip = clip; fire() end
function wait(s) _mock_update(s) end
function dipped() return Cassette.ducked end
function cutPaused() return Cassette.cinematicPaused end

-- Retail-style Talking Head, Cinematic, Movie and CVar stand-ins
CVARS = { Sound_EnableAllSound = "1", Sound_EnableDialog = "1" }
function GetCVar(name) return CVARS[name] end
function hooksecurefunc(tbl, name, fn)
  local orig = tbl[name]
  tbl[name] = function(...)
    local res = { orig(...) }
    fn(...)
    return unpack(res)
  end
end

THLine = nil
C_TalkingHead = {
  GetCurrentLineInfo = function()
    if not THLine then return nil end
    return THLine.displayInfo, 1, THLine.vo, THLine.duration, 1, 1, "NPC", "Line", true, nil
  end,
}
TalkingHeadFrame = CreateFrame("Frame", "TalkingHeadFrame", UIParent)
TalkingHeadFrame:Hide()
TalkingHeadFrame.isPlaying = false
TalkingHeadFrame.isClosing = false
TalkingHeadFrame.isInEditMode = false
TalkingHeadFrame.voHandle = nil
function TalkingHeadFrame:PlayCurrent()
  self.isPlaying = true
  self.isClosing = false
  self:Show()
end
function TalkingHeadFrame:CloseImmediately()
  self.isPlaying = false
  self.voHandle = nil
  self:Hide()
end
function TalkingHeadFrame:Close_OnFinished()
  self.isPlaying = false
  self.isClosing = false
  self:Hide()
end

CinematicFrame = CreateFrame("Frame", "CinematicFrame", UIParent)
CinematicFrame:Hide()
MovieFrame = CreateFrame("Frame", "MovieFrame", UIParent)
MovieFrame:Hide()
function MovieFrame:OnMovieFinished() self:Hide() end
IN_CINEMATIC = false
IN_SCENE = false
function InCinematic() return IN_CINEMATIC end
function IsInCinematicScene() return IN_SCENE end

function startTH(vo, duration, handle)
  THLine = { displayInfo = 100, vo = vo == nil and 9001 or vo, duration = duration or 6 }
  TalkingHeadFrame.isPlaying = true
  TalkingHeadFrame.isClosing = false
  TalkingHeadFrame.voHandle = handle
  TalkingHeadFrame:Show()
  _mock_fire("TALKINGHEAD_REQUESTED")
end
function endTH()
  THLine = nil
  TalkingHeadFrame.isClosing = true
  TalkingHeadFrame.voHandle = nil
  _mock_fire("TALKINGHEAD_CLOSE")
end
function startCinematic(scene)
  if scene then IN_SCENE = true else IN_CINEMATIC = true end
  CinematicFrame:Show()
  _mock_fire("CINEMATIC_START", true)
end
function stopCinematic()
  IN_CINEMATIC, IN_SCENE = false, false
  CinematicFrame:Hide()
  _mock_fire("CINEMATIC_STOP")
end
function startMovie(id)
  MovieFrame:Show()
  _mock_fire("PLAY_MOVIE", id or 42)
end
function finishMovie()
  MovieFrame:OnMovieFinished()
end

function lastD() return sentD[#sentD] end
function countD(v) local n = 0 for _, x in ipairs(sentD) do if x == v then n = n + 1 end end return n end
function lastC() return sentC[#sentC] end
function countC(v) local n = 0 for _, x in ipairs(sentC) do if x == v then n = n + 1 end end return n end
''')
JB = lua.table()
for name in lua.eval("ADDON_FILES").values():
    lua.eval("loadstring")(open(f"{d}/{name}.lua", encoding="utf-8").read(), "@" + name)("Cassette", JB)
lua.execute('''
_mock_fire("ADDON_LOADED", "Cassette"); _mock_fire("PLAYER_ENTERING_WORLD", true, false)
wait(1)
sentD, sentC = {}, {}
local send = Cassette.Send
Cassette.Send = function(self, cmd, arg)
  if cmd == "D" then sentD[#sentD + 1] = arg
  elseif cmd == "C" then sentC[#sentC + 1] = arg end
  return send(self, cmd, arg)
end
''')
steps = [
    # -- Existing Spoken ducking behavior --
    ("hooked Spoken's callbacks", 'assert(#SpokenFake.cbs == 4, #SpokenFake.cbs)'),
    ("quest line starts: dips to 30", 'say(QUEST); assert(dipped() and lastD() == "30")'),
    ("reads for 60 s (window closed, ran off): stays down, renewed every 25 s",
     'wait(60); assert(dipped()); assert(countD("30") == 3, countD("30"))'),
    ("line ends: still down 1 s later", 'say(nil); wait(1); assert(dipped(), "too early")'),
    ("and back up within 3 s", 'wait(2); assert(not dipped() and lastD() == "100")'),
    ("no more dip messages afterwards", 'local n = #sentD; wait(60); assert(#sentD == n, #sentD - n)'),
    ("back up even with no callback from Spoken", 'say(QUEST); wait(5); SpokenFake.clip = nil; wait(3.1); assert(not dipped())'),
    ("gap of 1 s between lines keeps it down",
     'say(QUEST); wait(5); say(nil); wait(1); say(QUEST); wait(10); assert(dipped()); say(nil); wait(3)'),
    ("pausing Spoken brings it back",
     'say(QUEST); wait(2); SpokenFake.paused = true; fire(); wait(3); assert(not dipped()); SpokenFake.paused = false; say(nil); wait(3)'),
    ("ambient chatter never dips", 'local n = #sentD; say(CHATTER); wait(120); assert(not dipped() and #sentD == n); say(nil)'),
    ("silent line never dips", 'say(SILENT); wait(5); assert(not dipped()); say(nil)'),
    ("quest line then chatter: back up", 'say(QUEST); wait(5); say(CHATTER); wait(3); assert(not dipped()); say(nil); wait(1)'),
    ("/tape duck 20 while reading", 'say(QUEST); SlashCmdList.CASSETTE("duck 20"); assert(dipped() and lastD() == "20", lastD()); say(nil); wait(3); SlashCmdList.CASSETTE("duck 30")'),
    ("/tape duck off ends it at once",
     'say(QUEST); SlashCmdList.CASSETTE("duck off"); assert(not dipped()); SlashCmdList.CASSETTE("duck on"); say(nil); wait(3)'),
    ("/tape duck chatter on",
     'SlashCmdList.CASSETTE("duck chatter on"); say(CHATTER); assert(dipped()); SlashCmdList.CASSETTE("duck chatter off"); wait(3); assert(not dipped()); say(nil)'),
    ("10 minutes without a break: back to full",
     'say(QUEST); wait(601); assert(not dipped(), "should give up"); wait(30); assert(not dipped(), "no re-dip while still reading")'),
    ("after real quiet, dips again", 'say(nil); wait(3); say(QUEST); assert(dipped()); say(nil); wait(3); assert(not dipped())'),

    # -- WoW native Talking Heads (shared toggle + shared duckLevel) --
    ("Talking Head starts: dips using shared duckLevel (30)",
     'assert(Cassette:HasTalkingHeads()); startTH(9001, 8, 77); assert(dipped() and lastD() == "30")'),
    ("shared slider /tape duck 20 updates active Talking Head dip",
     'SlashCmdList.CASSETTE("duck 20"); assert(dipped() and lastD() == "20", lastD()); SlashCmdList.CASSETTE("duck 30")'),
    ("TALKINGHEAD_CLOSE holds for duckHold then restores",
     'endTH(); wait(1); assert(dipped(), "restored too early"); wait(2); assert(not dipped() and lastD() == "100")'),
    ("SOUNDKIT_FINISHED matching voHandle starts quiet hold and restores",
     'startTH(9002, 10, 88); assert(dipped()); _mock_fire("SOUNDKIT_FINISHED", 999); wait(3); assert(dipped(), "wrong handle ended dip"); '
     '_mock_fire("SOUNDKIT_FINISHED", 88); wait(2.5); assert(not dipped() and lastD() == "100"); TalkingHeadFrame:Close_OnFinished()'),
    ("manual Talking Head dismiss (CloseImmediately, no TALKINGHEAD_CLOSE) restores",
     'startTH(9003, 12, 55); assert(dipped()); TalkingHeadFrame:CloseImmediately(); wait(2.5); assert(not dipped() and lastD() == "100")'),
    ("visual-only hide (VO still playing) stays ducked until VO finishes",
     'startTH(9004, 12, 66); assert(dipped()); TalkingHeadFrame:Hide(); wait(1); assert(dipped(), "visual hide ended VO dip"); '
     '_mock_fire("SOUNDKIT_FINISHED", 66); wait(2.5); assert(not dipped()); TalkingHeadFrame.isPlaying = false; TalkingHeadFrame.voHandle = nil'),
    ("Edit Mode showing TalkingHeadFrame never ducks",
     'local n = #sentD; TalkingHeadFrame.isInEditMode = true; TalkingHeadFrame.isPlaying = false; TalkingHeadFrame:Show(); '
     'wait(2); assert(not dipped() and #sentD == n); TalkingHeadFrame.isInEditMode = false; TalkingHeadFrame:Hide()'),
    ("unvoiced Talking Head (vo == 0) never ducks",
     'local n = #sentD; startTH(0, 6, nil); wait(1); assert(not dipped() and #sentD == n); TalkingHeadFrame:CloseImmediately()'),
    ("muted game Dialog CVar skips Talking Head duck",
     'local n = #sentD; CVARS.Sound_EnableDialog = "0"; startTH(9005, 6, nil); wait(1); assert(not dipped() and #sentD == n); '
     'CVARS.Sound_EnableDialog = "1"; TalkingHeadFrame:CloseImmediately()'),
    ("LOADING_SCREEN_ENABLED ends Talking Head cleanly",
     'startTH(9006, 15, 71); assert(dipped()); _mock_fire("LOADING_SCREEN_ENABLED"); wait(2.5); assert(not dipped()); TalkingHeadFrame:CloseImmediately()'),
    ("missed TALKINGHEAD_CLOSE falls back to duration deadline",
     'startTH(9007, 4, nil); assert(dipped()); wait(11); assert(not dipped()); TalkingHeadFrame:CloseImmediately()'),
    ("shared toggle off immediately ends Talking Head dip",
     'startTH(9008, 10, nil); assert(dipped()); CassetteDB.duck = false; Cassette:UpdateDuck(); assert(not dipped() and lastD() == "100"); '
     'CassetteDB.duck = true; TalkingHeadFrame:CloseImmediately(); wait(3)'),

    # -- Overlapping Spoken + Talking Heads --
    ("Spoken + Talking Head overlap: no double-duck, no early restore when Spoken ends first",
     'local before = #sentD; say(QUEST); assert(dipped() and #sentD == before + 1); '
     'startTH(9010, 15, 101); assert(dipped() and #sentD == before + 1, "double-ducked!"); '
     'say(nil); wait(4); assert(dipped(), "restored while Talking Head still active"); '
     'endTH(); wait(2.5); assert(not dipped() and lastD() == "100"); TalkingHeadFrame:Close_OnFinished()'),
    ("Talking Head + Spoken overlap: no double-duck, no early restore when Talking Head ends first",
     'local before = #sentD; startTH(9011, 15, 102); assert(dipped() and #sentD == before + 1); '
     'say(QUEST); assert(dipped() and #sentD == before + 1, "double-ducked!"); '
     'endTH(); wait(4); assert(dipped(), "restored while Spoken still active"); '
     'say(nil); wait(2.5); assert(not dipped() and lastD() == "100"); TalkingHeadFrame:Close_OnFinished()'),

    # -- Cinematics and Movies (independent pause/resume) --
    ("pauseCinematic defaults on", 'assert(CassetteDB.pauseCinematic == true)'),
    ("in-engine cinematic pauses after grace and resumes on CINEMATIC_STOP",
     'local n = #sentC; startCinematic(false); wait(0.2); assert(cutPaused() and lastC() == "1" and #sentC == n + 1); '
     'stopCinematic(); assert(not cutPaused() and lastC() == "0" and #sentC == n + 2)'),
    ("scripted scene cinematic pauses and resumes",
     'local n = #sentC; startCinematic(true); wait(0.2); assert(cutPaused() and lastC() == "1"); '
     'stopCinematic(); assert(not cutPaused() and lastC() == "0" and #sentC == n + 2)'),
    ("pre-rendered movie pauses on PLAY_MOVIE and resumes on MovieFrame hide (no STOP_MOVIE)",
     'local n = #sentC; startMovie(100); wait(0.2); assert(cutPaused() and lastC() == "1"); '
     'finishMovie(); assert(not cutPaused() and lastC() == "0" and #sentC == n + 2)'),
    ("failed-to-start / instant-skipped movie sends nothing",
     'local n = #sentC; startMovie(101); MovieFrame:Hide(); wait(0.5); assert(not cutPaused() and #sentC == n)'),
    ("overlapping cinematic -> movie transition: one C 1, no early C 0 on CINEMATIC_STOP",
     'local n = #sentC; startCinematic(false); wait(0.2); assert(cutPaused() and #sentC == n + 1); '
     'startMovie(102); wait(0.2); assert(cutPaused() and #sentC == n + 1, "sent extra C 1"); '
     'stopCinematic(); wait(1); assert(cutPaused() and #sentC == n + 1, "resumed during movie"); '
     'finishMovie(); assert(not cutPaused() and lastC() == "0" and #sentC == n + 2)'),
    ("pauseCinematic is independent of dialogue duck (duck=false, pauseCinematic=true)",
     'CassetteDB.duck = false; local nd, nc = #sentD, #sentC; startTH(9020, 8, nil); assert(not dipped() and #sentD == nd); '
     'startCinematic(false); wait(0.2); assert(cutPaused() and #sentC == nc + 1); '
     'stopCinematic(); assert(not cutPaused() and lastC() == "0"); TalkingHeadFrame:CloseImmediately(); CassetteDB.duck = true; wait(3)'),
    ("pauseCinematic off never sends C while dialogue duck still works",
     'CassetteDB.pauseCinematic = false; local nc = #sentC; startCinematic(false); wait(0.5); '
     'assert(not cutPaused() and #sentC == nc); startTH(9021, 8, nil); assert(dipped()); '
     'stopCinematic(); TalkingHeadFrame:CloseImmediately(); wait(3); CassetteDB.pauseCinematic = true'),
    ("overlapping cutscene + dialogue: dialogue ends mid-cutscene -> restores volume before cutscene ends",
     'startTH(9022, 10, nil); assert(dipped()); startCinematic(false); wait(0.2); assert(cutPaused()); '
     'TalkingHeadFrame:CloseImmediately(); wait(2.5); assert(not dipped() and lastD() == "100" and cutPaused()); '
     'stopCinematic(); assert(not cutPaused() and lastC() == "0")'),
    ("/tape cinematic off mid-cutscene resumes immediately; on pauses again",
     'startCinematic(false); wait(0.2); assert(cutPaused()); '
     'SlashCmdList.CASSETTE("cinematic off"); assert(not cutPaused() and lastC() == "0"); '
     'SlashCmdList.CASSETTE("cinematic on"); wait(0.2); assert(cutPaused() and lastC() == "1"); '
     'stopCinematic(); assert(not cutPaused() and lastC() == "0")'),
    ("companion reconnect mid-cutscene re-syncs C 1; after cutscene re-syncs C 0",
     'startCinematic(false); wait(0.2); assert(cutPaused()); local n = #sentC; '
     'Cassette.state.connected = false; Cassette:ApplyRecord({ 0, 0, 0, time() % 4096, 8, 0 }); '
     'assert(#sentC == n + 1 and lastC() == "1"); stopCinematic(); n = #sentC; '
     'Cassette.state.connected = false; Cassette:ApplyRecord({ 0, 0, 0, time() % 4096, 8, 0 }); '
     'assert(#sentC == n + 1 and lastC() == "0")'),
    ("PLAYER_LOGOUT during active dip and cutscene sends D 100 and C 0",
     'say(QUEST); startCinematic(false); wait(0.2); assert(dipped() and cutPaused()); '
     '_mock_fire("PLAYER_LOGOUT"); assert(not dipped() and lastD() == "100"); assert(not cutPaused() and lastC() == "0"); say(nil); stopCinematic()'),
    ("status prints dialogue and cinematic lines",
     'SlashCmdList.CASSETTE("status"); local out = table.concat(printed, "\\n"); '
     'assert(out:find("dip during dialogue:") and out:find("pause during cinematics:"))'),
]
ok = True
for label, code in steps:
    try:
        lua.execute(code)
        print("OK  ", label)
    except Exception as e:
        ok = False
        print("FAIL", label, "->", str(e).splitlines()[0])

# Also verify Classic/Forever unsupported-event guard (C_EventUtils.IsEventValid returning false for Talking Heads)
lua2 = lua51.LuaRuntime(unpack_returned_tuples=True)
lua2.execute(open(sys.argv[2], encoding="utf-8").read())
lua2.execute('''
INVALID_EVENTS = { TALKINGHEAD_REQUESTED = true, TALKINGHEAD_CLOSE = true }
C_EventUtils = { IsEventValid = function(ev) return not INVALID_EVENTS[ev] end }
-- Make RegisterEvent assert if an invalid event is registered!
local origCreate = CreateFrame
function CreateFrame(...)
  local f = origCreate(...)
  local reg = f.RegisterEvent
  f.RegisterEvent = function(self, ev)
    assert(not INVALID_EVENTS[ev], "registered unsupported event: " .. tostring(ev))
    return reg(self, ev)
  end
  return f
end
-- Existing user SavedVariables migration check (duck=false, duckLevel=15 preserved; pauseCinematic defaults true)
CassetteDB = { duck = false, duckLevel = 15, duckHold = 3.5, duckSources = { chatter = true } }
''')
JB2 = lua2.table()
for name in lua2.eval("ADDON_FILES").values():
    lua2.eval("loadstring")(open(f"{d}/{name}.lua", encoding="utf-8").read(), "@" + name)("Cassette", JB2)
try:
    lua2.execute('''
_mock_fire("ADDON_LOADED", "Cassette"); _mock_fire("PLAYER_ENTERING_WORLD", true, false)
assert(not Cassette:HasTalkingHeads(), "Classic should not report Talking Heads")
assert(CassetteDB.duck == false and CassetteDB.duckLevel == 15 and CassetteDB.duckHold == 3.5, "existing duck prefs changed")
assert(CassetteDB.duckSources.chatter == true, "existing duckSources changed")
assert(CassetteDB.pauseCinematic == true, "new pauseCinematic should default true")
sentC = {}
local send = Cassette.Send
Cassette.Send = function(self, cmd, arg) if cmd == "C" then sentC[#sentC + 1] = arg end return send(self, cmd, arg) end
_mock_fire("CINEMATIC_START"); _mock_update(0.2); assert(sentC[#sentC] == "1")
_mock_fire("CINEMATIC_STOP"); assert(sentC[#sentC] == "0")
''')
    print("OK   Classic unsupported-event guard + existing SavedVariables preservation + new pauseCinematic default")
except Exception as e:
    ok = False
    print("FAIL Classic guard + migration ->", str(e).splitlines()[0])

sys.exit(0 if ok else 1)
