-- Dialogue ducking (Spoken and WoW's native Talking Heads) and pausing during cinematics/movies.
--
-- Dialogue ducking:
--   One shared toggle (db.duck), level (db.duckLevel) and hold time (db.duckHold) govern both
--   Spoken's voiced lines and WoW's native Talking Heads (Retail / clients with C_TalkingHead).
--   Overlapping sources stay dipped without double-ducking and only restore after BOTH have
--   been quiet for db.duckHold seconds.
--
--   The companion fades the music app's mixer volume down to db.duckLevel % and back. Each
--   request holds for 40 s there (so a missed "back up" can't leave the music low), so while
--   dialogue continues the addon renews it every 25 s.
--
-- Cinematics and movies:
--   Independent toggle (db.pauseCinematic, default on). Watches CINEMATIC_START / CINEMATIC_STOP
--   (in-engine cinematics and scripted scenes) and PLAY_MOVIE / STOP_MOVIE + MovieFrame hooks
--   (pre-rendered movies, where WoW hides MovieFrame on finish/skip without firing STOP_MOVIE).
--   Sends C 1 when a cutscene starts and C 0 when all overlapping cinematics/movies have ended.
--   The companion pauses only if music was playing and restores only if Cassette paused it and
--   the player didn't take manual playback control meanwhile.

local _, JB = ...

local RENEW = 25
local LONGEST = 600       -- a dip that has lasted 10 minutes without a break ends anyway
local CUTSCENE_GRACE = 0.1  -- ignore instant-cancelled or failed-to-start cinematics/movies
local RECONCILE_GRACE = 0.25

local ducked, since, gaveUp, lastSent = false, 0, false, 0
local quietSince = nil   -- when all dialogue sources last went quiet (nil while active)
JB.ducked = false

-- Native Talking Head state
local thActive, thStartedAt, thDeadline, thVoHandle = false, 0, 0, nil
local thHooked = false

-- Native cinematic / movie state
local inCinematic, cinematicStartedAt = false, 0
local inMovie, movieStartedAt = false, 0
local cutsceneSince = nil
local cutscenePaused = false
local cutsceneEverSent = false
local cutsceneTimerPending = false
local cinematicHooked, movieHooked = false, false
JB.cinematicPaused = false

local function canRegisterEvent(event)
  if C_EventUtils and type(C_EventUtils.IsEventValid) == "function" then
    local ok, valid = pcall(C_EventUtils.IsEventValid, event)
    if ok then return valid == true end
  end
  return true
end

local function registerEvent(frame, event)
  if not canRegisterEvent(event) then return false end
  return pcall(frame.RegisterEvent, frame, event)
end

local function spoken()
  local S = _G.Spoken
  if type(S) == "table" and type(S.GetNowPlaying) == "function" then return S end
end

function JB:HasSpoken()
  return spoken() ~= nil
end

function JB:HasTalkingHeads()
  return (type(_G.C_TalkingHead) == "table" and type(_G.C_TalkingHead.GetCurrentLineInfo) == "function")
    or type(_G.TalkingHeadFrame) == "table"
end

-- Spoken's parts ("sources"), and whether their lines dip the music. Ambient NPC chatter in
-- cities and camps goes on almost without a break, so it doesn't; the rest is narration meant
-- for you. A part Cassette doesn't know yet dips.
JB.DUCK_SOURCES = {
  quests = true,      -- quest text
  gossip = true,      -- what NPCs say when you talk to them
  readables = true,   -- books, letters, plaques
  places = true,      -- zone lore when you arrive somewhere
  bosses = true,      -- boss stories
  chatter = false,    -- ambient lines NPCs say around you
}

function JB:DipsFor(key)
  local chosen = self.db.duckSources and self.db.duckSources[key]
  if chosen == nil then chosen = self.DUCK_SOURCES[key] end
  return chosen ~= false
end

-- Is Spoken reading something out loud right now that should dip the music?
local function spokenSpeaking()
  local S = spoken()
  if not S then return false end
  local ok, clip = pcall(S.GetNowPlaying, S)
  if not ok or type(clip) ~= "table" then return false end
  if clip.silent then return false end   -- words on screen only, or muted: nothing to hear
  local source = type(clip.source) == "table" and clip.source.key
  if source and not JB:DipsFor(source) then return false end
  local okP, paused = pcall(S.IsPaused, S)
  if okP and paused then return false end
  local okM, muted = pcall(S.IsMuted, S)
  if okM and muted then return false end
  return true
end

local function dialogSoundEnabled()
  if type(GetCVar) ~= "function" then return true end
  local okAll, all = pcall(GetCVar, "Sound_EnableAllSound")
  if okAll and all == "0" then return false end
  local okDlg, dlg = pcall(GetCVar, "Sound_EnableDialog")
  if okDlg and dlg == "0" then return false end
  return true
end

local function clearTalkingHead()
  if not thActive and not thVoHandle then return end
  thActive, thVoHandle = false, nil
  JB:UpdateDuck()
end

local function hookTalkingHead()
  local thf = _G.TalkingHeadFrame
  if thHooked or type(thf) ~= "table" then return end
  thHooked = true
  if hooksecurefunc then
    if type(thf.CloseImmediately) == "function" then
      pcall(hooksecurefunc, thf, "CloseImmediately", clearTalkingHead)
    end
    if type(thf.Close_OnFinished) == "function" then
      pcall(hooksecurefunc, thf, "Close_OnFinished", clearTalkingHead)
    end
    if type(thf.PlayCurrent) == "function" then
      pcall(hooksecurefunc, thf, "PlayCurrent", function()
        if thActive and thf.voHandle then thVoHandle = thf.voHandle end
      end)
    end
  end
  if type(thf.HookScript) == "function" then
    pcall(thf.HookScript, thf, "OnHide", function()
      -- Only stop if audio isn't still playing (some addons hide the box while keeping VO)
      if thf.isPlaying == false or not thf.voHandle then clearTalkingHead() end
    end)
  end
end

local function onTalkingHeadRequested()
  hookTalkingHead()
  if not dialogSoundEnabled() then return end
  local duration = nil
  local api = _G.C_TalkingHead
  if type(api) == "table" and type(api.GetCurrentLineInfo) == "function" then
    local ok, displayInfo, _, vo, dur = pcall(api.GetCurrentLineInfo)
    if ok then
      if not displayInfo or displayInfo == 0 then return end
      if vo ~= nil and vo == 0 then return end  -- unvoiced talking head
      if type(dur) == "number" and dur > 0 then duration = dur end
    end
  end
  local now = GetTime()
  thActive = true
  thStartedAt = now
  thDeadline = duration and (now + math.min(duration + 4, 120)) or (now + 30)
  local thf = _G.TalkingHeadFrame
  thVoHandle = (type(thf) == "table" and thf.voHandle) or nil
  JB:UpdateDuck()
end

-- Is a native WoW Talking Head actively speaking right now?
local function talkingHeadSpeaking(now)
  hookTalkingHead()
  if not thActive then return false end
  if not dialogSoundEnabled() then
    thActive, thVoHandle = false, nil
    return false
  end
  if thDeadline > 0 and now >= thDeadline then
    thActive, thVoHandle = false, nil
    return false
  end
  local thf = _G.TalkingHeadFrame
  if type(thf) == "table" then
    if thf.voHandle then thVoHandle = thf.voHandle end
    if now - thStartedAt >= RECONCILE_GRACE then
      if thf.isClosing == true then
        thActive, thVoHandle = false, nil
        return false
      end
      if thf.isPlaying == false and not thf.voHandle then
        thActive, thVoHandle = false, nil
        return false
      end
    end
  end
  return true
end

local function setDucked(on)
  if on == ducked then return end
  ducked, JB.ducked = on, on
  if on then since = GetTime() end
  lastSent = GetTime()
  JB:Send("D", tostring(on and JB.db.duckLevel or 100))
  JB:RefreshWidget()
end

-- Called on every Spoken or Talking Head change, and twice a second regardless. Works from
-- timestamps, not timers: it's called far more often than the wait it measures.
function JB:UpdateDuck()
  if not self.db or not self.db.duck then
    gaveUp, quietSince = false, nil
    setDucked(false)
    return
  end
  local now = GetTime()
  if spokenSpeaking() or talkingHeadSpeaking(now) then
    quietSince = nil
    if gaveUp then return end
    if ducked and now - since > LONGEST then
      gaveUp = true        -- don't dip again until all dialogue sources have really been quiet
      setDucked(false)
      self:Print("the music had been dipped for 10 minutes without a break, so it's back to full.")
      return
    end
    setDucked(true)
    return
  end
  -- Quiet. Back up only once all sources have stayed quiet for a moment: dialogue pauses briefly
  -- between lines, and the music shouldn't bob up and down.
  quietSince = quietSince or now
  if now - quietSince >= self.db.duckHold then
    gaveUp = false
    setDucked(false)
  end
end

--------------------------------------------------------------------------------
-- Cinematics and pre-rendered movies (independent pause/resume)
--------------------------------------------------------------------------------

local function hookCutsceneFrames()
  local cf = _G.CinematicFrame
  if not cinematicHooked and type(cf) == "table" and type(cf.HookScript) == "function" then
    cinematicHooked = true
    pcall(cf.HookScript, cf, "OnHide", function()
      if inCinematic then
        inCinematic = false
        JB:UpdateCutscene()
      end
    end)
  end
  local mf = _G.MovieFrame
  if not movieHooked and type(mf) == "table" then
    movieHooked = true
    if type(mf.HookScript) == "function" then
      pcall(mf.HookScript, mf, "OnShow", function()
        if not inMovie then
          inMovie = true
          movieStartedAt = GetTime()
          JB:UpdateCutscene()
        end
      end)
      pcall(mf.HookScript, mf, "OnHide", function()
        if inMovie then
          inMovie = false
          JB:UpdateCutscene()
        end
      end)
    end
    if hooksecurefunc and type(mf.OnMovieFinished) == "function" then
      pcall(hooksecurefunc, mf, "OnMovieFinished", function()
        if inMovie then
          inMovie = false
          JB:UpdateCutscene()
        end
      end)
    end
  end
end

local function reconcileCutscene(now)
  hookCutsceneFrames()
  if inMovie and now - movieStartedAt >= RECONCILE_GRACE then
    local mf = _G.MovieFrame
    if type(mf) == "table" and type(mf.IsShown) == "function" then
      local ok, shown = pcall(mf.IsShown, mf)
      if ok and not shown then inMovie = false end
    end
  end
  if inCinematic and now - cinematicStartedAt >= RECONCILE_GRACE then
    local sawSignal, stillIn = false, false
    if type(_G.InCinematic) == "function" then
      local ok, v = pcall(_G.InCinematic)
      if ok then sawSignal = true; if v then stillIn = true end end
    end
    if type(_G.IsInCinematicScene) == "function" then
      local ok, v = pcall(_G.IsInCinematicScene)
      if ok then sawSignal = true; if v then stillIn = true end end
    end
    local cf = _G.CinematicFrame
    if type(cf) == "table" and type(cf.IsShown) == "function" then
      local ok, v = pcall(cf.IsShown, cf)
      if ok then sawSignal = true; if v then stillIn = true end end
    end
    if sawSignal and not stillIn then inCinematic = false end
  end
end

local function detectActiveCutscene()
  local now = GetTime()
  if type(_G.InCinematic) == "function" then
    local ok, v = pcall(_G.InCinematic)
    if ok and v then inCinematic, cinematicStartedAt = true, now end
  end
  if type(_G.IsInCinematicScene) == "function" then
    local ok, v = pcall(_G.IsInCinematicScene)
    if ok and v then inCinematic, cinematicStartedAt = true, now end
  end
  local cf = _G.CinematicFrame
  if type(cf) == "table" and type(cf.IsShown) == "function" then
    local ok, v = pcall(cf.IsShown, cf)
    if ok and v then inCinematic, cinematicStartedAt = true, now end
  end
  local mf = _G.MovieFrame
  if type(mf) == "table" and type(mf.IsShown) == "function" then
    local ok, v = pcall(mf.IsShown, mf)
    if ok and v then inMovie, movieStartedAt = true, now end
  end
end

local function sendCutscene(on)
  if on == cutscenePaused then return end
  cutscenePaused, JB.cinematicPaused = on, on
  cutsceneEverSent = true
  if JB.Command then JB:Command("C", on and "1" or "0") else JB:Send("C", on and "1" or "0") end
  JB:RefreshWidget()
end

function JB:IsInCutscene()
  return inCinematic or inMovie
end

function JB:UpdateCutscene()
  local now = GetTime()
  reconcileCutscene(now)
  local want = self.db and self.db.pauseCinematic and (inCinematic or inMovie) or false
  if want then
    if cutscenePaused then return end
    cutsceneSince = cutsceneSince or now
    if now - cutsceneSince >= CUTSCENE_GRACE then
      sendCutscene(true)
    elseif not cutsceneTimerPending then
      cutsceneTimerPending = true
      C_Timer.After(CUTSCENE_GRACE, function()
        cutsceneTimerPending = false
        self:UpdateCutscene()
      end)
    end
  else
    cutsceneSince = nil
    if cutscenePaused then sendCutscene(false) end
  end
end

-- Re-sync cutscene state if the companion reconnects after a drop/Alt-Tab cover.
function JB:OnCompanionReconnected()
  if not self.db then return end
  if cutscenePaused and self.db.pauseCinematic and (inCinematic or inMovie) then
    self:Send("C", "1")
  elseif cutsceneEverSent and not cutscenePaused then
    self:Send("C", "0")
  end
end

function JB:OnLogout()
  thActive, thVoHandle = false, nil
  inCinematic, inMovie = false, false
  cutsceneSince = nil
  if ducked then
    ducked, self.ducked = false, false
    self:Send("D", "100")
  end
  if cutscenePaused then
    cutscenePaused, self.cinematicPaused = false, false
    self:Send("C", "0")
  end
end

local function hookSpoken()
  local S = spoken()
  if not S or type(S.RegisterCallback) ~= "function" or JB.duckHooked then return end
  JB.duckHooked = true
  local function changed() JB:UpdateDuck() end
  for _, event in ipairs({ "AUDIO_CHANGED", "CLIP_STARTED", "CLIP_STOPPED", "QUEUE_EMPTY" }) do
    pcall(S.RegisterCallback, S, event, changed)
  end
end

local function setupEvents()
  if JB.duckEventsFrame then return end
  local f = CreateFrame("Frame")
  JB.duckEventsFrame = f
  registerEvent(f, "TALKINGHEAD_REQUESTED")
  registerEvent(f, "TALKINGHEAD_CLOSE")
  registerEvent(f, "SOUNDKIT_FINISHED")
  registerEvent(f, "LOADING_SCREEN_ENABLED")
  registerEvent(f, "PLAYER_ENTERING_WORLD")
  registerEvent(f, "CINEMATIC_START")
  registerEvent(f, "CINEMATIC_STOP")
  registerEvent(f, "PLAY_MOVIE")
  registerEvent(f, "STOP_MOVIE")
  f:SetScript("OnEvent", function(_, event, a1)
    if event == "TALKINGHEAD_REQUESTED" then
      onTalkingHeadRequested()
    elseif event == "TALKINGHEAD_CLOSE" then
      clearTalkingHead()
    elseif event == "SOUNDKIT_FINISHED" then
      if thActive and thVoHandle and a1 == thVoHandle then clearTalkingHead() end
    elseif event == "LOADING_SCREEN_ENABLED" then
      clearTalkingHead()
    elseif event == "PLAYER_ENTERING_WORLD" then
      clearTalkingHead()
      inCinematic, inMovie = false, false
      detectActiveCutscene()
      JB:UpdateCutscene()
    elseif event == "CINEMATIC_START" then
      hookCutsceneFrames()
      inCinematic, cinematicStartedAt = true, GetTime()
      JB:UpdateCutscene()
    elseif event == "CINEMATIC_STOP" then
      inCinematic = false
      JB:UpdateCutscene()
    elseif event == "PLAY_MOVIE" then
      hookCutsceneFrames()
      inMovie, movieStartedAt = true, GetTime()
      JB:UpdateCutscene()
    elseif event == "STOP_MOVIE" then
      inMovie = false
      JB:UpdateCutscene()
    end
  end)
end

function JB:StartDuck()
  hookSpoken()
  hookTalkingHead()
  hookCutsceneFrames()
  setupEvents()
  detectActiveCutscene()
  self:UpdateCutscene()
  C_Timer.NewTicker(0.5, function()
    hookSpoken()        -- in case Spoken loaded late
    hookTalkingHead()   -- in case TalkingHeadFrame loaded late
    hookCutsceneFrames()
    self:UpdateDuck()   -- in case a callback or close event was missed
    self:UpdateCutscene()
    if ducked and GetTime() - lastSent > RENEW then
      lastSent = GetTime()
      self:Send("D", tostring(self.db.duckLevel))   -- still speaking: keep the dip going
    end
  end)
end

function JB:SetDuckLevel(percent)
  self.db.duckLevel = math.max(0, math.min(90, math.floor(percent + 0.5)))
  if ducked then
    lastSent = GetTime()
    self:Send("D", tostring(self.db.duckLevel))
  end
end
