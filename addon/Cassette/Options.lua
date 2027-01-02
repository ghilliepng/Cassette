-- The options window: right-click the player, /tape options, or WoW's addon menu.
--
--   Look     theme (Classic, Modern, EllesmereUI), accent colour; the font follows
--            EllesmereUI's, or the game's
--   Player   style, size, background, like button, equalizer, lock, show
--   Dialogue  dip during Spoken dialogue and Talking Heads (shared on/off + volume), plus
--             an independent pause during cinematics/cutscenes toggle
--   Spotify   companion and account status, set up on PC, first-time setup

local _, JB = ...

local UI = JB.UI
local W, H, COL = 560, 700, 240

local function apply()
  JB:ApplyLook()
  UI.RefreshAll()
end

-- A column that stacks controls downwards.
local function column(parent, x)
  local c = { y = -44 }
  function c.add(widget, height, gap)
    widget:SetPoint("TOPLEFT", parent, "TOPLEFT", x, c.y)
    c.y = c.y - (height or widget:GetHeight()) - (gap or 8)
    return widget
  end
  return c
end

local PARTS = {
  { "quests", "Quest text" },
  { "gossip", "NPCs talking to you" },
  { "readables", "Books and letters" },
  { "places", "Zone lore" },
  { "bosses", "Boss stories" },
  { "chatter", "NPC chatter around you" },
}

-- The music app the player follows (the first-time setup shows it too).
function JB:MusicChoice(parent, width)
  local choices = {}
  for _, a in ipairs(JB.MUSIC_APPS) do
    choices[#choices + 1] = { a[1], a[3] and (a[2] .. " (beta)") or a[2] }
  end
  return UI.Choice(parent, "The player shows and controls", choices, width,
    function() return (JB:MusicApp()) end, function(v) JB:SetMusicApp(v) end)
end

-- The theme and player style choices (the first-time setup shows them too).
function JB:ThemeChoice(parent, width)
  local themes = {}
  for _, key in ipairs(UI.THEME_ORDER) do themes[#themes + 1] = { key, UI.THEMES[key].name } end
  return UI.Choice(parent, "Theme", themes, width,
    function() return JB:ThemeKey() end,
    function(v) JB.db.theme = v; apply() end)
end

function JB:StyleChoice(parent, width)
  local layouts = {}
  for _, key in ipairs(self.LAYOUT_ORDER) do layouts[#layouts + 1] = { key, self.LAYOUTS[key].name } end
  return UI.Choice(parent, "Player style", layouts, width,
    function() return JB.db.layout end,
    function(v) JB.db.layout = v; apply() end)
end

function JB:StripChoice(parent, width)
  local choices = { { "auto", "Auto" } }
  for _, p in ipairs(self.STRIP_POSITIONS) do
    choices[#choices + 1] = { p[1], p[2] }
  end
  return UI.Choice(parent, "Signal strip position", choices, width,
    function() return JB:StripPosition() end,
    function(v) JB:SetStripPosition(v) end)
end

function JB:CreateOptions()
  local f = UI.Window("CassetteOptions", W, H, "Cassette")
  self.options = f
  local db = self.db
  f:SetScript("OnShow", UI.RefreshAll)

  -- left: looks and the player
  local L = column(f, 16)
  L.add(UI.Heading(f, "Look"), 16, 6)
  L.add(self:ThemeChoice(f, COL), nil, 10)
  local accent = L.add(UI.Choice(f, "Accent colour (progress bar, highlights)", {
    { "spotify", "Spotify green" }, { "class", "Class colour" }, { "custom", "Custom colour" },
  }, COL - 30, function() return db.accent end, function(v) db.accent = v; apply() end), nil, 8)
  local swatch = UI.Swatch(f,
    function() return unpack(db.accentColor) end,
    function(r, g, b) db.accentColor, db.accent = { r, g, b }, "custom"; apply() end)
  swatch:SetPoint("BOTTOMRIGHT", accent, "BOTTOMRIGHT", 30, 1)
  local fontNote = L.add(UI.Text(f, 11, "dim"), 14, 16)
  fontNote:SetWidth(COL)
  table.insert(UI.refreshers, function()
    fontNote:SetText(_G.EllesmereUI and "Font: EllesmereUI's (change it there)" or "Font: your game's")
  end)

  L.add(UI.Heading(f, "Player"), 16, 6)
  L.add(self:StyleChoice(f, COL), nil, 10)
  L.add(UI.Slider(f, "Size", 0.6, 2, 0.05, function(v) return ("%d%%"):format(v * 100 + 0.5) end,
    function() return db.scale end,
    function(v) db.scale = v; JB:ApplyLook() end))
  L.add(UI.Slider(f, "Background", 0, 1, 0.05, function(v) return ("%d%%"):format(v * 100 + 0.5) end,
    function() return db.bgAlpha end,
    function(v) db.bgAlpha = v; JB:ApplyLook() end))
  L.add(UI.Check(f, "Like button (Spotify)", function() return db.showLike ~= false end,
    function(v) db.showLike = v; JB:RefreshWidget() end), 18, 4)
  L.add(UI.Check(f, "Equalizer instead of album art", function() return db.coverEq == true end,
    function(v) db.coverEq = v; JB:RefreshWidget() end), 18, 4)
  L.add(UI.Check(f, "Lock in place", function() return db.locked end, function(v) db.locked = v end), 18, 4)
  L.add(UI.Check(f, "Show the player", function() return db.shown end,
    function(v) JB:SetShown(v) end), 18, 4)
  L.add(JB:HideIdleCheck(f), 18, 4)
  L.add(UI.Check(f, "Minimap icon", function() return db.minimapIcon end,
    function(v) db.minimapIcon = v; JB:RefreshMinimapIcon() end), 18, 6)
  local reset = L.add(UI.Button(f, "Reset position", 110, function()
    db.point, db.scale = JB.DEFAULTS.point, 1
    apply()
  end), 22, 16)
  -- beside it: the column has no room for another row
  local keys = UI.Button(f, "Keybinds...", 110, function()
    if not JB.ShowKeybinds then   -- Keybinds.lua is new: some clients need a full restart
      JB:Print("restart WoW once to finish installing the keybinds.")
      return
    end
    f:Hide()
    JB:ShowKeybinds()
  end)
  keys:SetPoint("LEFT", reset, "RIGHT", 8, 0)
  f.keybindsButton = keys

  -- right: dialogue, cinematics and the music app
  local R = column(f, 16 + COL + 48)
  R.add(UI.Heading(f, "Dialogue and cinematics"), 16, 4)
  local spokenNote = R.add(UI.Text(f, 11, "dim"), 14, 4)
  f.dialogueNote = spokenNote
  table.insert(UI.refreshers, function()
    local hasSpoken = JB.HasSpoken and JB:HasSpoken()
    local hasTH = JB.HasTalkingHeads and JB:HasTalkingHeads()
    if hasSpoken and hasTH then
      spokenNote:SetText("Affects Spoken dialogue and Talking Heads.")
    elseif hasTH then
      spokenNote:SetText("Talking Heads (and Spoken, if installed).")
    elseif hasSpoken then
      spokenNote:SetText("Spoken is installed.")
    else
      spokenNote:SetText("Spoken isn't installed: waits for it.")
    end
  end)
  f.duckCheck = R.add(UI.Check(f, "Reduce volume during dialogue", function() return db.duck end,
    function(v) db.duck = v; JB:UpdateDuck() end), 18, 6)
  f.duckLevelSlider = R.add(UI.Slider(f, "How low", 0, 90, 5, function(v) return ("%d%% of your volume"):format(v) end,
    function() return db.duckLevel end,
    function(v) JB:SetDuckLevel(v) end), nil, 6)
  f.duckHoldSlider = R.add(UI.Slider(f, "Back up after quiet for", 1, 5, 0.5, function(v) return ("%.1f s"):format(v) end,
    function() return db.duckHold end,
    function(v) db.duckHold = v end), nil, 4)
  R.add(UI.Text(f, 11.5), 14, 3):SetText("Spoken sources:")
  for _, p in ipairs(PARTS) do
    R.add(UI.Check(f, p[2], function() return JB:DipsFor(p[1]) end, function(v)
      db.duckSources = db.duckSources or {}
      db.duckSources[p[1]] = v
      JB:UpdateDuck()
    end), 18, 1)
  end
  R.y = R.y - 4
  f.cinematicCheck = R.add(UI.Check(f, "Pause during cinematics and cutscenes",
    function() return db.pauseCinematic end,
    function(v) db.pauseCinematic = v; if JB.UpdateCutscene then JB:UpdateCutscene() end end), 18, 6)

  R.y = R.y - 4
  R.add(UI.Heading(f, "Music app"), 16, 6)
  R.add(JB:MusicChoice(f, COL), nil, 8)
  f.stripChoice = R.add(JB:StripChoice(f, COL), nil, 10)
  -- the status can run to three lines: the buttons sit under it, wherever it ends
  local status = R.add(UI.Text(f, 11.5), 14, 6)
  status:SetWidth(COL)
  status:SetSpacing(3)
  f.spotifyStatus = status
  table.insert(UI.refreshers, function() JB:RefreshOptionsStatus() end)
  local setup = UI.Button(f, "Set up on PC", 110, function()
    JB:Command("SETUP")
    JB:Print("the Connect Spotify window is open on your PC (Alt+Tab if it's behind the game).")
  end, true)
  setup:SetPoint("TOPLEFT", status, "BOTTOMLEFT", 0, -10)
  f.setupButton = setup   -- (Spotify's: shown when it's the music app)
  local first = UI.Button(f, "First-time setup", 110, function()
    f:Hide()
    if JB.ShowSetup then JB:ShowSetup() end
  end)
  first:SetPoint("LEFT", setup, "RIGHT", 8, 0)
  f.firstButton = first
  -- a new version of the app is out: install it from here
  local update = UI.Button(f, "Update app", 110, function() JB:UpdateApp() end, true)
  update:SetPoint("TOPLEFT", setup, "BOTTOMLEFT", 0, -6)
  f.updateButton = update
end

-- The app's and the account's state, kept current while the window is open (Widget.lua calls
-- this whenever news arrives).
function JB:RefreshOptionsStatus()
  if self.RefreshNews then self:RefreshNews() end   -- (the What's new window's app line too)
  local f = self.options
  if not f or not f.spotifyStatus or not f:IsShown() then return end
  local s = self.state
  local function hex(r, g, b) return ("|cff%02x%02x%02x"):format(r * 255, g * 255, b * 255) end
  local good, bad, dim = hex(self:Accent()), "|cffff6b6b", hex(self:Colour("dim"))
  local spotify = self:IsSpotify()
  local text = ("Cassette app: %s|r"):format(s.connected and good .. "running" or bad .. "not running")
  if not s.connected and not self.isForever then text = text .. "\n" .. dim .. "Needs version 0.4.0 or newer.|r" end
  if spotify then
    text = text .. ("\nSpotify account: %s|r"):format(s.account and good .. "connected" or bad .. "not connected")
    if not s.account then text = text .. "\n" .. dim .. "Connect it for playlists, liked songs and search.|r" end
  else
    if self:MusicBeta() then text = text .. "\n" .. dim .. JB.BETA_NOTE .. "|r" end
    text = text .. "\n" .. dim .. "Playlists, liked songs and search: Spotify only.|r"
    if s.connected and not self:AppFollowsMusicApp() then
      text = text .. "\n" .. bad .. ("Update the app to use it with %s.|r"):format(self:MusicName())
    end
  end
  if s.appUpdating then
    text = text .. "\n" .. good .. ("Updating the app to %s...|r"):format(s.appUpdating)
  elseif s.appNewest then
    text = text .. "\n" .. good .. ("A new version of the app is out: %s|r"):format(s.appNewest)
  elseif s.appOld then
    text = text .. "\n" .. bad .. "The app is out of date: get the new one from GitHub.|r"
  end
  f.spotifyStatus:SetText(text)
  if f.updateButton then f.updateButton:SetShown(s.appNewest and s.connected and true or false) end
  if f.setupButton then   -- "Set up on PC" connects Spotify: only there for Spotify
    f.setupButton:SetShown(spotify)
    f.firstButton:ClearAllPoints()
    if spotify then
      f.firstButton:SetPoint("LEFT", f.setupButton, "RIGHT", 8, 0)
    else
      f.firstButton:SetPoint("TOPLEFT", f.spotifyStatus, "BOTTOMLEFT", 0, -10)
    end
    f.updateButton:ClearAllPoints()
    f.updateButton:SetPoint("TOPLEFT", spotify and f.setupButton or f.firstButton, "BOTTOMLEFT", 0, -6)
  end
end

function JB:ToggleOptions()
  if not self.options then self:CreateOptions() end
  self.options:SetShown(not self.options:IsShown())
end

-- "Hide the player at login when no music is playing" (the first-time setup shows it too)
function JB:HideIdleCheck(parent)
  return UI.Check(parent, "Hide at login if no music is playing",
    function() return JB.db.hideIdle end,
    function(v) JB.db.hideIdle = v; if not v then JB.db.autoShow = false end end)
end

-- The button: left-click shows or hides the player, right-click opens the options.
local function onButton(button)
  if button == "RightButton" then JB:ToggleOptions() else JB:ToggleShown() end
end

local function tooltip(tt)
  tt:AddLine("Cassette")
  tt:AddLine("Left-click: show or hide the player", 1, 1, 1)
  tt:AddLine("Right-click: options", 1, 1, 1)
end

-- WoW's addon menu (the compartment by the minimap), where the client has one
function Cassette_OnAddonCompartmentClick(_, button)
  onButton(button)
end

-- The minimap icon. Through LibDBIcon when another addon has loaded it (so minimap button
-- collectors gather it); otherwise Cassette's own button on the minimap's edge, dragged round
-- it. No libraries are bundled.
local function placeIcon(b)
  local a = math.rad(JB.db.minimapAngle or 200)
  local r = (Minimap:GetWidth() / 2) + 10
  b:ClearAllPoints()
  b:SetPoint("CENTER", Minimap, "CENTER", math.cos(a) * r, math.sin(a) * r)
end

function JB:CreateMinimapIcon()
  if self.minimapIcon or self.dbIcon or not Minimap then return end
  local LS = _G.LibStub
  local LDB = LS and LS("LibDataBroker-1.1", true)
  local DBI = LS and LS("LibDBIcon-1.0", true)
  if LDB and DBI then
    local launcher = LDB:NewDataObject("Cassette", {
      type = "launcher", icon = JB.MEDIA .. "icon",
      OnClick = function(_, button) onButton(button) end, OnTooltipShow = tooltip,
    })
    self.db.minimapLDB = self.db.minimapLDB or {}
    self.db.minimapLDB.hide = not self.db.minimapIcon
    DBI:Register("Cassette", launcher, self.db.minimapLDB)
    self.dbIcon = DBI
    return
  end
  local b = CreateFrame("Button", "CassetteMinimapButton", Minimap)
  self.minimapIcon = b
  b:SetSize(31, 31)
  b:SetFrameStrata("MEDIUM")
  b:SetFrameLevel(8)
  b:RegisterForClicks("LeftButtonUp", "RightButtonUp")
  b:RegisterForDrag("LeftButton")
  b:SetHighlightTexture("Interface\\Minimap\\UI-Minimap-ZoomButton-Highlight")
  local icon = b:CreateTexture(nil, "BACKGROUND")
  icon:SetSize(20, 20)
  icon:SetPoint("CENTER", 0, 1)
  icon:SetTexture(JB.MEDIA .. "icon")
  local border = b:CreateTexture(nil, "OVERLAY")
  border:SetSize(53, 53)
  border:SetPoint("TOPLEFT")
  border:SetTexture("Interface\\Minimap\\MiniMap-TrackingBorder")
  b:SetScript("OnClick", function(_, button) onButton(button) end)
  b:SetScript("OnEnter", function()
    GameTooltip:SetOwner(b, "ANCHOR_LEFT")
    tooltip(GameTooltip)
    GameTooltip:Show()
  end)
  b:SetScript("OnLeave", function() GameTooltip:Hide() end)
  b:SetScript("OnDragStart", function()
    b:SetScript("OnUpdate", function()
      local mx, my = Minimap:GetCenter()
      local px, py = GetCursorPosition()
      local scale = Minimap:GetEffectiveScale()
      JB.db.minimapAngle = math.deg(math.atan2(py / scale - my, px / scale - mx))
      placeIcon(b)
    end)
  end)
  b:SetScript("OnDragStop", function() b:SetScript("OnUpdate", nil) end)
  placeIcon(b)
  b:SetShown(self.db.minimapIcon and true or false)
end

function JB:RefreshMinimapIcon()
  if self.dbIcon then
    self.db.minimapLDB.hide = not self.db.minimapIcon
    if self.db.minimapIcon then self.dbIcon:Show("Cassette") else self.dbIcon:Hide("Cassette") end
  elseif self.minimapIcon then
    self.minimapIcon:SetShown(self.db.minimapIcon and true or false)
  end
end

-- A page in WoW's own Settings, with a button to the options window, where the client has it
local ev = CreateFrame("Frame")
ev:RegisterEvent("PLAYER_LOGIN")
ev:SetScript("OnEvent", function()
  pcall(JB.CreateMinimapIcon, JB)   -- (every addon is loaded by now, LibDBIcon included)
  if not (Settings and Settings.RegisterCanvasLayoutCategory and Settings.RegisterAddOnCategory) then return end
  local panel = CreateFrame("Frame")
  local text = UI.Text(panel, 13)
  text:SetPoint("TOPLEFT", 16, -16)
  text:SetText("Cassette: your music in a compact player.")
  local open = UI.Button(panel, "Open Cassette options", 160, function()
    if SettingsPanel then HideUIPanel(SettingsPanel) end
    JB:ToggleOptions()
  end, true)
  open:SetPoint("TOPLEFT", text, "BOTTOMLEFT", 0, -12)
  pcall(function()
    local category = Settings.RegisterCanvasLayoutCategory(panel, "Cassette")
    Settings.RegisterAddOnCategory(category)
  end)
end)

--------------------------------------------------------------------------------
-- Showcase (/cassette showcase [search]): for the download pages' screenshots. Steps through
-- each theme and layout, the browser, the options and the setup window; at each, asks the app
-- (SHOT) to save a picture of just that part of the screen, and (CLIP) records the compact
-- player opening and closing as a GIF. Puts everything back afterwards.
--------------------------------------------------------------------------------

-- The screen rectangle (pixels from the top-left) around some frames, with a margin.
local function shotRect(frames)
  local _, ph = GetPhysicalScreenSize()
  local k = ph / 768
  local l, b, r, t
  for _, fr in ipairs(frames) do
    if fr and fr:IsShown() and fr:GetLeft() then
      local s = fr:GetEffectiveScale()
      local fl, fb, fr2, ft = fr:GetLeft() * s, fr:GetBottom() * s, fr:GetRight() * s, fr:GetTop() * s
      l, b = math.min(l or fl, fl), math.min(b or fb, fb)
      r, t = math.max(r or fr2, fr2), math.max(t or ft, ft)
    end
  end
  if not l then return nil end
  local pad = 24
  local x, y = math.max(0, math.floor(l * k) - pad), math.max(0, math.floor(ph - t * k) - pad)
  return x, y, math.floor((r - l) * k) + 2 * pad, math.floor((t - b) * k) + 2 * pad
end

-- The rest of the interface hides for the pictures, as Alt+Z does (UIParent and everything on
-- it; Alt+Z itself can belong to another program, like NVIDIA's overlay). Cassette's frames sit
-- on a holder of their own meanwhile, at the same scale, so they stay on screen and the pictures
-- show only Cassette and the world behind it. Afterwards everything goes back.
local lifted = {}
local function liftFrames(frames)
  local holder = _G.CassetteShowcase or CreateFrame("Frame", "CassetteShowcase", nil)
  holder:SetScale(UIParent:GetEffectiveScale())
  holder:SetAllPoints(UIParent)
  holder:Show()
  for _, fr in ipairs(frames) do
    if fr and not lifted[fr] then
      local strata, level = fr:GetFrameStrata(), fr:GetFrameLevel()
      lifted[fr] = { fr:GetParent(), strata, level }
      fr:SetParent(holder)
      if strata then fr:SetFrameStrata(strata) end
      if level then fr:SetFrameLevel(level) end
    end
  end
end
local function dropFrames()
  for fr, was in pairs(lifted) do
    fr:SetParent(was[1] or UIParent)
    if was[2] then fr:SetFrameStrata(was[2]) end
    if was[3] then fr:SetFrameLevel(was[3]) end
    lifted[fr] = nil
  end
  if _G.CassetteShowcase then _G.CassetteShowcase:Hide() end
end

local function inCombat() return InCombatLockdown and InCombatLockdown() end
local hidUI = false
local function hideInterface()
  if inCombat() or not UIParent:IsShown() then return end
  if SetUIVisibility then pcall(SetUIVisibility, false) end
  if UIParent:IsShown() then pcall(UIParent.Hide, UIParent) end
  hidUI = not UIParent:IsShown()
end
local function showInterface()
  if not hidUI then return end
  if inCombat() then   -- the game doesn't allow it in combat: as soon as that ends
    C_Timer.After(1, showInterface)
    return
  end
  if SetUIVisibility then pcall(SetUIVisibility, true) end
  if not UIParent:IsShown() then pcall(UIParent.Show, UIParent) end
  hidUI = false
end

function JB:Showcase(search)
  if self.showcasing then return end
  if not self.state.connected then
    self:Print("start the Cassette app first: it saves the pictures.")
    return
  end
  if inCombat() then
    self:Print("showcase: not in combat.")
    return
  end
  self.showcasing = true
  local db = self.db
  local saved = { theme = db.theme, layout = db.layout, point = db.point, scale = db.scale, shown = db.shown,
    accent = db.accent }
  local mine = self:ThemeKey()
  local function look(theme, layout)
    db.theme, db.layout, db.shown, db.scale, db.accent = theme, layout, true, 1.15, "spotify"
    db.point = { "TOPLEFT", "UIParent", "TOPLEFT", 60, -100 }   -- up and to the left, clear of your character
    if self.widget then self.widget.peekForce = nil end
    self:ApplyLook()
  end
  -- the windows go there too, and back to where they were afterwards
  local moved = {}
  local function place(f)
    if not f then return end
    if not moved[f] then
      local pts = {}
      for n = 1, (f.GetNumPoints and f:GetNumPoints() or 0) do pts[n] = { f:GetPoint(n) } end
      moved[f] = pts
    end
    f:ClearAllPoints()
    f:SetPoint("TOPLEFT", UIParent, "TOPLEFT", 60, -60)
  end
  local function putBack()
    for f, pts in pairs(moved) do
      f:ClearAllPoints()
      if #pts == 0 then f:SetPoint("CENTER") end
      for _, pt in ipairs(pts) do f:SetPoint(unpack(pt)) end
    end
  end
  local function hidePlayer()   -- (the options still show the real "Show the player")
    self.playerOutOfShot = true
    self:RefreshWidget()
  end
  local function hideWindows()
    if self.browser then self.browser:Hide() end
    if self.options then self.options:Hide() end
    if self.setup then self.setup:Hide() end
  end
  local steps = {}
  for _, theme in ipairs(UI.THEME_ORDER) do
    steps[#steps + 1] = { "theme-" .. theme, function() hideWindows() look(theme, "bar") end, function() return { self.widget } end }
  end
  for _, layout in ipairs({ "stackedBelow", "stackedAbove", "slim", "card", "peek" }) do
    steps[#steps + 1] = { "layout-" .. layout, function() look(mine, layout) end, function() return { self.widget } end }
  end
  steps[#steps + 1] = { "layout-peek-open", function() look(mine, "peek") self.widget.peekForce = true end,
    function() return { self.widget } end }
  -- the compact player opening and closing, recorded by the app: the picture's area is the
  -- closed player's, made taller by what opens (it's high on the screen: it opens downwards)
  steps[#steps + 1] = { "peek-hover", function() look(mine, "peek") end, function() return { self.widget } end,
    clip = function(x, y, w, h)
      local f, L = self.widget, self.LAYOUTS.peek
      local _, ph = GetPhysicalScreenSize()
      h = h + math.ceil((L.full - L.h) * f:GetEffectiveScale() * ph / 768)
      self:Send("CLIP", ("peek-hover %d %d %d %d %d"):format(x, y, w, h, 4200))
      C_Timer.After(0.9, function() f.peekForce = true end)
      C_Timer.After(2.7, function() f.peekForce = nil end)
    end, wait = 5 }
  steps[#steps + 1] = { "browser-liked", function()
    look(mine, "bar")
    if not (self.browser and self.browser:IsShown()) then self:ToggleBrowser() end
    self:OpenTab(3, "L")
  end, function() return { self.widget, self.browser } end }
  if search then
    steps[#steps + 1] = { "browser-search", function()
      if self.browser and self.browser.search then self.browser.search:SetText(search) end
      self:BrowserCommand("FD", search, 0)
    end,
      function() return { self.widget, self.browser } end }
  end
  steps[#steps + 1] = { "options", function()
    hideWindows()
    hidePlayer()
    if not (self.options and self.options:IsShown()) then self:ToggleOptions() end
    place(self.options)
  end, function() return { self.options } end }
  steps[#steps + 1] = { "setup", function() hideWindows() hidePlayer() self:ShowSetup() place(self.setup) end,
    function() return { self.setup } end }

  local function lift() liftFrames({ self.widget, self.browser, self.options, self.setup }) end
  -- Everything back as it was. Safe to call twice: also run by a watchdog, so a failed step can't
  -- leave the interface hidden.
  local done = false
  local function finish()
    if done then return end
    done = true
    pcall(hideWindows)
    if self.widget then self.widget.peekForce = nil end
    db.theme, db.layout, db.point, db.scale, db.shown = saved.theme, saved.layout, saved.point, saved.scale, saved.shown
    db.accent = saved.accent
    self.playerOutOfShot = nil
    if self.browser and self.browser.search then pcall(self.browser.search.SetText, self.browser.search, "") end
    pcall(self.ApplyLook, self)
    pcall(putBack)
    dropFrames()
    showInterface()
    self.showcasing = nil
    self:Print("showcase done: the pictures are in the app's folder (%LOCALAPPDATA%\Cassette\showcase).")
  end
  lift()
  self:Print(("showcase: %d pictures, about %d seconds. Your interface hides meanwhile, and comes back at the "
    .. "end. Keep WoW in front and the mouse away from Cassette."):format(#steps, #steps * 5 + 3))
  local i = 0
  local function nextStep()
    if done then return end
    i = i + 1
    local step = steps[i]
    if not step then return finish() end
    local ok, err = pcall(step[2])
    if not ok then self:Print("showcase: " .. tostring(err)) end
    lift()   -- the browser and the windows are made the first time they open
    self:PollFast(4)   -- the cover and song pictures are redrawn for the new look: read them soon
    C_Timer.After(4, function()
      local shot, why = pcall(function()
        local x, y, w, h = shotRect(step[3]())
        if x and step.clip then
          step.clip(x, y, w, h)
        elseif x then
          self:Send("SHOT", ("%s %d %d %d %d"):format(step[1], x, y, w, h))
        end
      end)
      if not shot then self:Print("showcase: " .. tostring(why)) end
      C_Timer.After(step.wait or 1, nextStep)
    end)
  end
  C_Timer.After(3, function()   -- time to read the message first
    hideInterface()
    nextStep()
  end)
  C_Timer.After(#steps * 5 + 30, finish)   -- the watchdog (the GIF takes a few seconds more)
end
