-- The bar: cover, song and artist (pictures drawn by the companion), controls, progress.
--
-- Its parts are made once; a layout (JB.LAYOUTS) places, sizes and shows them, so switching
-- layout in the options is instant. The companion draws the cover at the layout's size (it's
-- told with the LOOK message) and the text strips 16 and 14 units high (render.py), so all
-- layouts use those text heights.
--
--  bar             [ART] Title             |< || >|  )) 70%  ~
--                  [   ] Artist                         1:42 / 3:05
--                        ===========---------------------------
--
--  stacked         [a] Title                     stacked (controls above) has the two
--  (controls       [a] Artist       1:42 / 3:05  rows on top, then the song and the
--   below)         ====------------------------  progress
--                  x        |< || >|        ~
--                  ))  ======O---------  70%
--
--  slim            [a] Title ...  ))  |< || >|  ~     (one thin line)
--
--  card            [   big cover   ]
--                  Title / Artist and time / progress / the stacked layout's two rows
--
--  compact         [a] Title          opens under the mouse into the stacked layout
--                  [a] Artist   1:42 / 3:05
--                  ====--------------------
--
--  )) is the speaker (click to mute). In the bar, hovering it and the number brings out a
--  slider beside the player; the wheel changes the volume anywhere. ~ is the browser (a note).
--  The stacked, card and compact layouts have a heart at the end of the title's line (Spotify's
--  Liked Songs); the others leave it to /tape like.

local _, JB = ...

local M = JB.MEDIA
local TITLE_H, ARTIST_H = 16, 14   -- render.TITLE_UNITS / ARTIST_UNITS

-- (text: a string, or a function giving one, or nil for none. binding: the control's id in
-- Keybinds.lua: its key is added, and a button with no text of its own gets a tooltip once bound)
local function tip(owner, text, binding)
  owner:HookScript("OnEnter", function(self)
    local t = type(text) == "function" and text() or text
    local key = binding and JB.BoundKey and JB:BoundKey(binding)
    if key then t = (t or JB:BindingLabel(binding)) .. " |cffaaaaaa(" .. key .. ")|r" end
    if not t then return end
    GameTooltip:SetOwner(self, "ANCHOR_TOP")
    GameTooltip:SetText(t, 1, 1, 1)
    GameTooltip:Show()
  end)
  owner:HookScript("OnLeave", function() GameTooltip:Hide() end)
end

-- an icon in the theme's colours (UI.lua), with a tooltip
local function iconButton(parent, icon, size, onClick, text, colour, binding)
  local b = JB.UI.Icon(parent, icon, size, onClick, colour)
  if text or binding then tip(b, text, binding) end
  return b
end

-- A clipped line holding one text picture, which scrolls back and forth when it's too long.
local function textLine(parent)
  local clip = CreateFrame("Frame", nil, parent)
  clip:SetClipsChildren(true)
  clip.tex = clip:CreateTexture(nil, "ARTWORK")
  clip.tex:SetPoint("LEFT", clip, "LEFT", 0, 0)
  clip.width, clip.offset, clip.phase, clip.timer = 0, 0, "hold", 0
  return clip
end

local function scrollLine(line, elapsed)
  local over = line.width - line:GetWidth()
  if over <= 0.5 then
    if line.offset ~= 0 then
      line.offset = 0
      line.tex:SetPoint("LEFT", line, "LEFT", 0, 0)
    end
    return
  end
  line.timer = line.timer + elapsed
  if line.phase == "hold" then
    if line.timer > 2.5 then line.phase, line.timer = "move", 0 end
  elseif line.phase == "move" then
    line.offset = math.min(over, line.offset + elapsed * 20)
    if line.offset >= over then line.phase, line.timer = "end", 0 end
  elseif line.timer > 2 then
    line.phase, line.timer, line.offset = "hold", 0, 0
  end
  line.tex:SetPoint("LEFT", line, "LEFT", -line.offset, 0)
end

local function clock(sec)
  sec = math.max(0, math.floor(sec))
  return ("%d:%02d"):format(math.floor(sec / 60), sec % 60)
end

local function put(el, point, rel, relPoint, x, y)
  el:ClearAllPoints()
  el:SetPoint(point, rel, relPoint, x, y)
end

-- the progress bar: a line across, `y` units up from the bottom (or down from the top if top)
local function bar(f, left, right, y, top)
  f.barBg:ClearAllPoints()
  local p = top and "TOP" or "BOTTOM"
  f.barBg:SetPoint(p .. "LEFT", f, p .. "LEFT", left, y)
  f.barBg:SetPoint(p .. "RIGHT", f, p .. "RIGHT", -right, y)
end

--------------------------------------------------------------------------------
-- Layouts
--------------------------------------------------------------------------------

-- The rows the stacked, card and compact layouts share, `y` units down from the top:
--   controls row   shuffle on the left, previous / play / next in the middle, the note on the
--                  right, the gaps either side of the middle three the same
--   volume row     the speaker on the left, the slider, the number on the right
-- The play button is what sits in the middle. Its centre is 13 + 8 + 16 + 6 + 10 = 53 units into
-- the 86-wide group (CreateWidget), 10 right of the group's centre; previous and next are drawn
-- 28.75 units either side of it. Shuffle, the group's first button, is moved out of it to the
-- left edge (ApplyLook puts it back for the other layouts). Shuffle and the note have about the
-- same empty margin in their pictures (1.6 and 2.8 units), so the same inset on both sides leaves
-- equal gaps (within a tenth of a unit).
local PLAY_OFF_CENTRE = 53 - 86 / 2
local EDGE = 9
local function controlsRow(f, y)
  put(f.shuffle, "LEFT", f, "TOPLEFT", EDGE, y)
  put(f.controls, "CENTER", f, "TOP", -PLAY_OFF_CENTRE, y)
  put(f.list, "RIGHT", f, "TOPRIGHT", -EDGE, y)
end

local function volumeRow(f, y)
  f.volume:SetWidth(16)
  put(f.volume, "LEFT", f, "TOPLEFT", 9, y)
  put(f.volText, "RIGHT", f, "TOPRIGHT", -8, y)
  f.volText:SetJustifyH("RIGHT")
  f.volInline:ClearAllPoints()
  f.volInline:SetPoint("LEFT", f, "TOPLEFT", 32, y)
  f.volInline:SetPoint("RIGHT", f, "TOPRIGHT", -42, y)   -- (room for "100%")
end

-- the time at the right end of the artist's line (the artist line leaves it room)
local TIME_W = 64
local function timeBeside(f, artistY)
  put(f.time, "RIGHT", f, "TOPRIGHT", -8, artistY - 7)
end

-- the heart, at the right end of the title's line (`y`: the line's top). The title gives up
-- LIKE_W units for it while it shows (RefreshWidget).
local LIKE_W = 18
local function heartAt(f, y)
  put(f.like, "RIGHT", f, "TOPRIGHT", -7, y - TITLE_H / 2)
end

-- the small cover with the song and artist beside it (and the time), `y` units down from the top
local function songBlock(f, y, w)
  put(f.cover, "TOPLEFT", f, "TOPLEFT", 6, y)
  put(f.title, "TOPLEFT", f, "TOPLEFT", 46, y - 2)
  f.title:SetSize(w - 54, TITLE_H)
  heartAt(f, y - 0.5)   -- (1.5 above the title's middle: the time below is close)
  put(f.artist, "TOPLEFT", f, "TOPLEFT", 46, y - 19)
  f.artist:SetSize(w - 54 - TIME_W, ARTIST_H)
  timeBeside(f, y - 19)
end

-- (rows evenly spaced: about 9 units between what shows of each)
local LAYOUTS = {
  bar = {
    name = "Bar", w = 360, h = 48, cover = 40,
    place = function(f)
      put(f.cover, "TOPLEFT", f, "TOPLEFT", 4, -4)
      put(f.title, "TOPLEFT", f, "TOPLEFT", 50, -5)
      f.title:SetSize(128, TITLE_H)
      put(f.artist, "TOPLEFT", f, "TOPLEFT", 50, -22)
      f.artist:SetSize(214, ARTIST_H)
      put(f.controls, "LEFT", f, "TOPLEFT", 186, -13)
      put(f.volume, "LEFT", f.controls, "RIGHT", 14, 0)
      put(f.list, "LEFT", f.volume, "RIGHT", 7, 0)
      put(f.time, "RIGHT", f, "TOPRIGHT", -7, -29)
      bar(f, 50, 7, 6)
      return { artist = true, volume = true, time = true, status = 214 }
    end,
  },
  -- the compact layout, open, always
  stackedBelow = {
    name = "Stacked, controls below", w = 220, h = 92, cover = 32,
    place = function(f)
      songBlock(f, -4, 220)
      bar(f, 6, 6, -44, true)   -- (right under the song: the time is just above its end)
      controlsRow(f, -61)
      volumeRow(f, -81)
      return { artist = true, volume = true, time = true, status = 166, slider = true, like = LIKE_W }
    end,
  },
  stackedAbove = {
    name = "Stacked, controls above", w = 220, h = 90, cover = 32,
    place = function(f)
      controlsRow(f, -12)
      volumeRow(f, -32)
      songBlock(f, -45, 220)
      bar(f, 6, 6, 4)
      return { artist = true, volume = true, time = true, status = 166, slider = true, like = LIKE_W }
    end,
  },
  slim = {
    name = "Slim", w = 300, h = 26, cover = 22,
    place = function(f)
      put(f.cover, "TOPLEFT", f, "TOPLEFT", 2, -2)
      put(f.list, "RIGHT", f, "RIGHT", -5, 1)
      put(f.controls, "RIGHT", f.list, "LEFT", -10, 0)
      -- just the speaker: its slider (with the number) comes out on hover
      f.volume:SetWidth(16)
      put(f.volume, "RIGHT", f.controls, "LEFT", -8, 0)
      put(f.title, "LEFT", f, "LEFT", 30, 1)
      f.title:SetSize(126, TITLE_H)
      bar(f, 26, 2, 1)
      return { artist = false, volume = true, volNumber = false, time = false, status = 126 }
    end,
  },
  -- the big cover, then the same rows as the stacked layouts
  card = {
    name = "Card", w = 200, h = 287, cover = 188,
    place = function(f)
      put(f.cover, "TOPLEFT", f, "TOPLEFT", 6, -6)
      put(f.title, "TOPLEFT", f, "TOPLEFT", 8, -201)
      f.title:SetSize(184, TITLE_H)
      heartAt(f, -201)
      put(f.artist, "TOPLEFT", f, "TOPLEFT", 8, -218)
      f.artist:SetSize(184 - TIME_W, ARTIST_H)
      timeBeside(f, -218)
      bar(f, 6, 6, -239, true)
      controlsRow(f, -256)
      volumeRow(f, -276)
      return { artist = true, volume = true, time = true, status = 184, slider = true, like = LIKE_W }
    end,
  },
  -- Small cover, song and artist, the progress along the bottom edge. Under the mouse it opens
  -- (h -> full) into the stacked layout, each row fading in as the edge passes it; it opens away
  -- from the nearer screen edge (PinPeekEdge).
  peek = {
    name = "Compact, opens on hover", w = 220, h = 50, full = 92, cover = 32,
    place = function(f)
      songBlock(f, -4, 220)
      bar(f, 6, 6, -44, true)   -- (the bottom edge when closed; the rows open out below it)
      controlsRow(f, -61)
      volumeRow(f, -81)
      f.peekRows = { { need = 71, f.list, f.controls }, { need = 88, f.volume, f.volInline } }   -- (a row fades in over the 10 units before its need: never below the closed h)
      return { artist = true, volume = true, time = true, status = 166, slider = true, peek = true, like = LIKE_W }
    end,
  },
}
JB.LAYOUTS = LAYOUTS
JB.LAYOUT_ORDER = { "bar", "stackedBelow", "stackedAbove", "slim", "card", "peek" }

local function layout()
  return LAYOUTS[JB.db.layout] or LAYOUTS.bar
end

--------------------------------------------------------------------------------
-- Building, placing, looks
--------------------------------------------------------------------------------

function JB:PlaceWidget()
  local f = self.widget
  if not f then return end
  local p = self.db.point
  f:SetScale(self.db.scale)
  f:ClearAllPoints()
  f:SetPoint(p[1], UIParent, p[3], p[4], p[5])
  if self.PlaceBrowser then self:PlaceBrowser() end
end

-- Layout, size, theme, colours, font: after any change in the options.
function JB:ApplyLook()
  local f = self.widget
  if not f then return end
  local L, T = layout(), self:Theme()
  f:SetSize(L.w, L.h)
  f.cover:SetSize(L.cover, L.cover)
  self:LayoutEq(L.cover)
  -- (rows the compact layout faded out come back in the others)
  for _, el in ipairs({ f.list, f.controls, f.time, f.volume, f.volInline }) do el:SetAlpha(1) el:Show() end
  put(f.shuffle, "LEFT", f.controls, "LEFT", 0, 0)   -- (back at the start of the group: controlsRow moves it)
  -- the volume as the bar has it: speaker and number together (volumeRow spreads them out)
  f.volume:SetWidth(44)   -- (room for "100%")
  put(f.volText, "LEFT", f.speaker, "RIGHT", 4, 0)
  f.volText:SetJustifyH("LEFT")
  f.volText:Show()
  local shows = L.place(f)
  f.layoutShows = shows
  f.titleW = f.title:GetWidth()   -- (less the heart's room while it shows: RefreshWidget)
  f.volume:SetShown(shows.volume)
  f.volText:SetShown(shows.volNumber ~= false)
  f.time:SetShown(shows.time)
  f.status:SetWidth(shows.status)
  f.sub:SetWidth(shows.status)
  f.peekLayout, f.peek, f.peekWant, f.peekIdle = shows.peek, 0, 0, 0
  f.volInline:SetShown(shows.slider == true)
  f.popVolume = shows.volume and not shows.slider
  f.volPop:Hide()
  JB.UI.Skin(f, "bar", self.db.bgAlpha or 0.88)
  JB.UI.Skin(f.volPop, "bar", math.max(0.95, self.db.bgAlpha or 0.88))
  local P = T.progress
  f.barBg:SetColorTexture(P.bg[1], P.bg[2], P.bg[3], P.bg[4])
  f.barBg:SetHeight(P.h)
  if P.texture then
    f.bar:SetTexture(P.texture)
    f.bar:SetVertexColor(self:Accent())
  else
    f.bar:SetColorTexture(self:Accent())
    f.bar:SetVertexColor(1, 1, 1, 1)
  end
  self:ApplyFonts()
  JB.UI.RefreshAll()   -- colours (a font change can reset them) and the open windows' looks
  self:PlaceWidget()
  self:SendLook()
  if self.ApplyBrowserLook then self:ApplyBrowserLook() end
  if f.peekLayout then self:ApplyPeek() end
  self:HoldSmallCover()
  self:RefreshWidget()
end

-- A layout with a bigger cover (Card's) than the picture on screen was drawn for would stretch it
-- and blur it for the second or two the companion takes to send a sharp one. Show the plain tile
-- meanwhile; ShowArt puts the new picture in. If none comes (the LOOK went unseen), the old one
-- comes back after a few seconds: blurry beats empty.
function JB:HoldSmallCover()
  local f = self.widget
  if not (f.shownArt and f.coverPx) then return end
  local need = layout().cover * self:PPU100() / 100
  if f.coverPx >= need * 0.8 then
    if f.coverHeld then
      f.coverHeld = nil
      f.cover:SetTexture(f.coverPath)
    end
    return
  end
  if f.coverHeld then return end
  local held = {}
  f.coverHeld = held
  f.cover:SetColorTexture(0.15, 0.15, 0.17, 1)
  C_Timer.After(5, function()
    if f.coverHeld == held then
      f.coverHeld = nil
      f.cover:SetTexture(f.coverPath)
      f.cover:SetTexCoord(0, 1, 0, 1)
    end
  end)
end

-- Tell the companion the cover size, accent colour, theme and font, so its pictures match. Only
-- when something changed: each message is a flash in the corner.
function JB:SendLook()
  local r, g, b = self:Accent()
  local arg = ("%d %d %d %d %s %s"):format(layout().cover, r * 255 + 0.5, g * 255 + 0.5, b * 255 + 0.5,
    self:ThemeKey(), self:FontPath())
  if arg ~= self.lookSent then
    self.lookSent = arg
    self:Send("LOOK", arg)
  end
end

--------------------------------------------------------------------------------
-- Volume: the slider and the mouse wheel
--------------------------------------------------------------------------------

-- Shows a new volume (0-100) at once; with `send`, tells the companion (one message: each is a
-- flash in the corner). Turning it up unmutes, as the app does.
function JB:SetVolumeTo(v, send)
  local s = self.state
  v = math.max(0, math.min(100, math.floor(v + 0.5)))
  s.volume = v
  if v > 0 then s.muted = false end
  self:RefreshWidget()
  if send then self:Command("V", tostring(v)) end
end

-- The mouse wheel: 5 a notch, shown at once and sent once the wheel rests.
local wheelGen, wheelTarget = 0, nil
function JB:WheelVolume(delta)
  local from = wheelTarget or self.state.volume   -- (a record arriving meanwhile can hold the old one)
  local v = math.max(0, math.min(100, from + (delta > 0 and 5 or -5)))
  wheelTarget = v
  self:SetVolumeTo(v)
  wheelGen = wheelGen + 1
  local mine = wheelGen
  C_Timer.After(0.4, function()
    if mine ~= wheelGen then return end
    wheelTarget = nil
    self:Command("V", tostring(v))
  end)
end

-- A slider: a track, the fill (the accent; purple while Spoken dips the music, grey when muted)
-- and a knob. Drag it, click along it or use the wheel; one message when the button's let go.
function JB:VolumeSlider(parent)
  local sl = CreateFrame("Frame", nil, parent)
  sl:SetSize(100, 14)
  sl:EnableMouse(true)
  sl:EnableMouseWheel(true)
  sl.track = sl:CreateTexture(nil, "ARTWORK")
  sl.track:SetPoint("LEFT", sl, "LEFT", 0, 0)
  sl.track:SetPoint("RIGHT", sl, "RIGHT", 0, 0)
  sl.track:SetHeight(3)
  sl.fill = sl:CreateTexture(nil, "ARTWORK", nil, 1)
  sl.fill:SetPoint("LEFT", sl.track, "LEFT", 0, 0)
  sl.fill:SetHeight(3)
  sl.knob = sl:CreateTexture(nil, "OVERLAY")
  sl.knob:SetTexture(M .. "dot")
  sl.knob:SetTexCoord(0.36, 0.64, 0.36, 0.64)   -- (just the dot)
  sl.knob:SetSize(9, 9)
  local function cursor()
    local left, w = sl:GetLeft(), sl:GetWidth()
    if not left or not w or w <= 0 then return self.state.volume end
    local x = GetCursorPosition() / sl:GetEffectiveScale()
    return math.max(0, math.min(100, math.floor((x - left) / w * 100 + 0.5)))
  end
  function sl:Paint()
    local s = JB.state
    local v = sl.dragging and sl.value or s.volume
    local w = sl.track:GetWidth()
    sl.fill:SetWidth(math.max(0.01, w * v / 100))
    sl.knob:ClearAllPoints()
    sl.knob:SetPoint("CENTER", sl.track, "LEFT", w * v / 100, 0)
    local P = JB:Theme().progress
    sl.track:SetColorTexture(P.bg[1], P.bg[2], P.bg[3], math.max(P.bg[4], 0.8))
    if s.muted then
      sl.fill:SetColorTexture(JB:Colour("faint"))
    elseif JB.ducked then
      sl.fill:SetColorTexture(0.71, 0.55, 1)
    else
      sl.fill:SetColorTexture(JB:Accent())
    end
    sl.knob:SetVertexColor(JB:Colour("text"))
  end
  sl:SetScript("OnMouseDown", function(_, button)
    if button ~= "LeftButton" then return end
    sl.dragging, sl.value = true, cursor()
    self:SetVolumeTo(sl.value)
  end)
  sl:SetScript("OnMouseUp", function()
    if not sl.dragging then return end
    sl.dragging = false
    self:SetVolumeTo(sl.value, true)
  end)
  sl:SetScript("OnUpdate", function()
    if not sl.dragging then return end
    local v = cursor()
    if v ~= sl.value then
      sl.value = v
      self:SetVolumeTo(v)
    end
  end)
  sl:SetScript("OnMouseWheel", function(_, delta) self:WheelVolume(delta) end)
  sl:SetScript("OnSizeChanged", function() sl:Paint() end)
  return sl
end

-- The slider that comes out of the speaker and number: shown while the mouse is on them or on
-- it, on the side of the player with more room (above it, low on the screen).
function JB:VolumePop(elapsed)
  local f = self.widget
  local pop = f.volPop
  if not f.volume:IsShown() then
    pop:Hide()
    return
  end
  if f.volume:IsMouseOver() or pop.slider.dragging or (pop:IsShown() and pop:IsMouseOver()) then
    f.popIdle = 0
    if not pop:IsShown() then
      local _, cy = f:GetCenter()
      local screenH = UIParent:GetHeight() * UIParent:GetEffectiveScale()
      f.popAbove = not cy or cy * f:GetEffectiveScale() < screenH / 2
      local vx = (f.volume:GetCenter() or 0) - (f:GetLeft() or 0)
      local gap = 2 * JB.UI.Outset("bar") + 3
      pop:ClearAllPoints()
      if f.popAbove then
        pop:SetPoint("BOTTOM", f, "TOPLEFT", vx, gap)
      else
        pop:SetPoint("TOP", f, "BOTTOMLEFT", vx, -gap)
      end
      pop:SetClampedToScreen(true)
      pop:Show()
      -- (the number too, when the player has no room for it)
      local number = not f.volText:IsShown()
      pop.text:SetShown(number)
      pop.slider:SetPoint("RIGHT", pop, "RIGHT", number and -42 or -12, 0)
      pop.slider:Paint()
    end
  elseif pop:IsShown() then
    f.popIdle = (f.popIdle or 0) + elapsed
    if f.popIdle > 0.35 then pop:Hide() end
  end
end

--------------------------------------------------------------------------------
-- The compact layout opening under the mouse
--------------------------------------------------------------------------------

local function smooth(t) return t * t * (3 - 2 * t) end

-- Every frame: opens while the mouse is on it (or it's being used: seeking, the slider, the
-- browser hanging off it), closes a moment after it leaves.
function JB:Peek(elapsed)
  local f = self.widget
  -- (peekForce: held open for the showcase's pictures)
  if f:IsMouseOver() or f.peekForce or f.seeking or f.volInline.dragging or (self.browser and self.browser:IsShown()) then
    f.peekIdle, f.peekWant = 0, 1
  else
    f.peekIdle = f.peekIdle + elapsed
    if f.peekIdle > 0.4 then f.peekWant = 0 end
  end
  if f.peek == f.peekWant then return end
  if f.peek == 0 then self:PinPeekEdge() end
  local step = elapsed / (f.peekWant == 1 and 0.2 or 0.16)
  f.peek = f.peekWant == 1 and math.min(1, f.peek + step) or math.max(0, f.peek - step)
  self:ApplyPeek()
end

-- The height for how far open it is, and each row's fade: a row shows as the edge passes it.
function JB:ApplyPeek()
  local f, L = self.widget, layout()
  local h = L.h + (L.full - L.h) * smooth(f.peek)
  f:SetHeight(h)
  for _, row in ipairs(f.peekRows) do
    local a = math.max(0, math.min(1, (h - row.need) / 10 + 1))
    for _, el in ipairs(row) do
      el:SetAlpha(a)
      el:SetShown(a > 0)
    end
  end
end

-- Holds the compact layout by its top edge, so it opens downwards, or low on the screen by its
-- bottom edge, so it opens upwards. `keep`: the same edge as before (after moving it).
function JB:PinPeekEdge(keep)
  local f = self.widget
  local left, top, bottom = f:GetLeft(), f:GetTop(), f:GetBottom()
  if not left or not top or not bottom then return end
  if not keep or f.peekUp == nil then
    local screenH = UIParent:GetHeight() * UIParent:GetEffectiveScale()
    f.peekUp = (top + bottom) / 2 * f:GetEffectiveScale() < screenH / 2
  end
  f:ClearAllPoints()
  if f.peekUp then
    f:SetPoint("BOTTOMLEFT", UIParent, "BOTTOMLEFT", left, bottom)
  else
    f:SetPoint("TOPLEFT", UIParent, "BOTTOMLEFT", left, top)
  end
end

--------------------------------------------------------------------------------
-- The controls: the player's buttons and the keybinds (Keybinds.lua) both come through here.
-- A change shows straight away; the companion confirms.
--------------------------------------------------------------------------------

function JB:PlayPause()
  local s = self.state
  s.position, s.anchor = self:Position(), GetTime()
  s.playing = not s.playing
  self:RefreshWidget()
  self:Command("P")
end

function JB:NextSong()
  self:Command("N")
end

function JB:PreviousSong()
  self:Command("B")
end

function JB:ToggleShuffle()
  local s = self.state
  if not self:CanShuffle() then
    self:Print(("%s doesn't let other apps shuffle: use the shuffle in %s itself."):format(
      self:MusicName(), self:MusicName()))
    return
  end
  s.shuffle = not s.shuffle
  self:RefreshWidget()
  if self.RefreshBrowser then self:RefreshBrowser() end
  self:Command("S")
end

function JB:ToggleMute()
  self.state.muted = not self.state.muted
  self:RefreshWidget()
  self:Command("M")
end

-- the heart: like the song playing, or take it out; says why if it can't
function JB:LikeSong()
  local why = self:Like()
  if why then self:Print(why) end
end

function JB:OpenOrCloseBrowser()
  if self.ToggleBrowser then
    self:ToggleBrowser()
  else  -- Browser.lua is new: some clients only load new files after a full restart
    self:Print("restart WoW once to finish installing the browser.")
  end
end

function JB:CreateWidget()
  local f = CreateFrame("Frame", "CassetteWidget", UIParent)
  self.widget = f
  f:SetFrameStrata("MEDIUM")
  f:SetClampedToScreen(true)
  f:SetMovable(true)
  f:EnableMouse(true)
  f:RegisterForDrag("LeftButton")
  -- (its background and border are the theme's: JB.UI.Skin in ApplyLook)

  f.cover = f:CreateTexture(nil, "ARTWORK")
  f.cover:SetColorTexture(0.15, 0.15, 0.17, 1)
  -- the equalizer, in the cover's place when the options say so (LayoutEq, AnimateEq)
  f.eq = CreateFrame("Frame", nil, f)
  f.eq:SetAllPoints(f.cover)
  f.eq.bars = {}
  f.eq:Hide()
  f.title = textLine(f)
  f.artist = textLine(f)

  -- status lines, shown instead of the song when there's something to say
  f.status = f:CreateFontString(nil, "OVERLAY")
  self:SetFont(f.status, 12)
  f.status:SetPoint("LEFT", f.title, "LEFT", 1, 0)
  f.status:SetJustifyH("LEFT")
  JB.UI.Role(f.status, "text")
  f.sub = f:CreateFontString(nil, "OVERLAY")
  self:SetFont(f.sub, 10.5)
  f.sub:SetPoint("LEFT", f.artist, "LEFT", 1, 0)
  f.sub:SetJustifyH("LEFT")
  JB.UI.Role(f.sub, "dim")

  -- shuffle / previous / play / next, together
  f.controls = CreateFrame("Frame", nil, f)
  f.controls:SetSize(86, 20)   -- (its sizes and gaps: controlsRow's PLAY_OFF_CENTRE counts on them)
  f.shuffle = iconButton(f.controls, "shuffle", 13, function() self:ToggleShuffle() end, nil, function(hover)
    if not self.state.shuffle then return nil end
    if hover then return self:AccentLight() end
    return self:Accent()
  end, "SHUFFLE")
  f.shuffle:SetPoint("LEFT")
  f.prev = iconButton(f.controls, "prev", 16, function() self:PreviousSong() end, nil, nil, "PREVIOUS")
  f.prev:SetPoint("LEFT", f.controls, "LEFT", 13 + 8, 0)   -- (past shuffle, 13 wide; not tied to it: controlsRow moves shuffle away)
  f.play = iconButton(f.controls, "play", 20, function() self:PlayPause() end, nil, nil, "PLAYPAUSE")
  f.play:SetPoint("LEFT", f.prev, "RIGHT", 6, 0)
  f.next = iconButton(f.controls, "next", 16, function() self:NextSong() end, nil, nil, "NEXT")
  f.next:SetPoint("LEFT", f.play, "RIGHT", 6, 0)

  -- volume: a speaker (click to mute) and the number. Hovering them brings out a slider just
  -- outside the player (most layouts have no room for one); the compact layout has its own row.
  -- The mouse wheel over any of it changes the volume too.
  f.volume = CreateFrame("Frame", nil, f)
  f.volume:SetSize(44, 16)   -- (room for "100%")
  -- (takes the mouse itself: hovering it is hovering the volume, not the player)
  f.volume:EnableMouse(true)
  f.volume:SetScript("OnMouseUp", function(_, button)
    if button == "RightButton" and self.ToggleOptions then self:ToggleOptions() end
  end)
  f.volume:EnableMouseWheel(true)
  f.volume:SetScript("OnMouseWheel", function(_, delta) self:WheelVolume(delta) end)
  -- (no tooltip: the volume slider comes out where it would be)
  f.speaker = iconButton(f.volume, "speaker", 13, function() self:ToggleMute() end)
  f.speaker:SetPoint("LEFT")
  f.speaker:EnableMouseWheel(true)
  f.speaker:SetScript("OnMouseWheel", function(_, delta) self:WheelVolume(delta) end)
  f.vol = f.speaker   -- (its older name)
  f.volText = f.volume:CreateFontString(nil, "OVERLAY")
  self:SetFont(f.volText, 11)
  f.volText:SetPoint("LEFT", f.speaker, "RIGHT", 4, 0)

  -- the slider that comes out on hover, and the compact layout's own
  local pop = CreateFrame("Frame", nil, f)
  f.volPop = pop
  pop:SetSize(132, 22)
  pop:SetFrameLevel(f:GetFrameLevel() + 20)
  pop:EnableMouse(true)
  pop:Hide()
  pop.slider = self:VolumeSlider(pop)
  pop.slider:SetPoint("LEFT", pop, "LEFT", 12, 0)
  pop.slider:SetPoint("RIGHT", pop, "RIGHT", -12, 0)
  -- the number, for a layout with no room for it beside the speaker (slim)
  pop.text = pop:CreateFontString(nil, "OVERLAY")
  self:SetFont(pop.text, 11)
  pop.text:SetPoint("RIGHT", pop, "RIGHT", -10, 0)
  pop.text:SetJustifyH("RIGHT")
  f.volInline = self:VolumeSlider(f)

  f.list = iconButton(f, "note", 15, function() self:OpenOrCloseBrowser() end, function()
    return self:IsSpotify() and "Your music: playlists, liked songs, search"
      or "Playlists, liked songs and search: Spotify only, for now"
  end, nil, "BROWSER")

  -- the heart: the song playing in your Spotify Liked Songs, or not. Filled in the accent colour
  -- when it is; faint while the app checks a new song, or when it can't be used (the tooltip says why).
  f.like = iconButton(f, "heart", 14, function() self:LikeSong() end, function()
    return self:LikeBlocked() or (self.state.like == 2 and "Remove from your Liked Songs" or "Save to your Liked Songs")
  end, function(hover)
    if self.state.like ~= 2 or self:LikeBlocked() then return nil end
    if hover then return self:AccentLight() end
    return self:Accent()
  end, "LIKE")
  f.like:Hide()

  f.time = f:CreateFontString(nil, "OVERLAY")
  self:SetFont(f.time, 10.5)
  f.time:SetJustifyH("RIGHT")
  JB.UI.Role(f.time, "dim")

  f.barBg = f:CreateTexture(nil, "ARTWORK")
  f.bar = f:CreateTexture(nil, "OVERLAY")
  f.bar:SetPoint("TOPLEFT", f.barBg, "TOPLEFT")
  f.bar:SetPoint("BOTTOMLEFT", f.barBg, "BOTTOMLEFT")
  f.bar:SetWidth(0.01)

  -- seeking: click the progress bar, or press and slide along it. The bar and time follow the
  -- mouse; one message goes when the button is let go (each message is a flash in the corner).
  -- The area is taller than the line, so it's easy to hit.
  local seek = CreateFrame("Frame", nil, f)
  f.seek = seek
  seek:SetPoint("LEFT", f.barBg, "LEFT", 0, 0)
  seek:SetPoint("RIGHT", f.barBg, "RIGHT", 0, 0)
  seek:SetHeight(10)
  seek:EnableMouse(true)
  local function seekTip()
    if not f.seekHover and not f.seeking then return end
    local text
    if self:CanSeek() then
      text = clock(self:SeekTarget())
    elseif self:SeekNeedsUpdate() then
      text = "Update the Cassette app to jump around in songs"
    end
    if text then
      GameTooltip:SetOwner(seek, "ANCHOR_CURSOR")
      GameTooltip:SetText(text, 1, 1, 1)
      GameTooltip:Show()
    else
      GameTooltip:Hide()
    end
  end
  f.seekTip = seekTip
  seek:SetScript("OnEnter", function()
    f.seekHover = true
    f.barBg:SetHeight(self:Theme().progress.h + 2)   -- thicker under the mouse: it can be clicked
    seekTip()
  end)
  seek:SetScript("OnLeave", function()
    f.seekHover = false
    if not f.seeking then f.barBg:SetHeight(self:Theme().progress.h) end
    GameTooltip:Hide()
  end)
  seek:SetScript("OnMouseDown", function(_, button)
    if button == "LeftButton" and self:CanSeek() then
      f.seeking = true
      self:UpdateProgress()
    end
  end)
  seek:SetScript("OnMouseUp", function(_, button)
    if button == "RightButton" then
      if self.ToggleOptions then self:ToggleOptions() end
      return
    end
    if not f.seeking then return end
    f.seeking = false
    if not f.seekHover then
      f.barBg:SetHeight(self:Theme().progress.h)
      GameTooltip:Hide()
    end
    if not self:CanSeek() then return end   -- (the song ended or the app went away meanwhile)
    local s = self.state
    local target = self:SeekTarget()
    s.position, s.anchor = target, GetTime()   -- show it straight away; the companion confirms
    self:RefreshWidget()
    self:Command("SK", tostring(target))
  end)

  -- moving (unless locked), options on right-click
  f:SetScript("OnDragStart", function() if not self.db.locked then f:StartMoving() end end)
  f:SetScript("OnDragStop", function()
    f:StopMovingOrSizing()
    -- the compact layout: kept by the edge it opens from, so it closes back to the same place
    if f.peekLayout then self:PinPeekEdge(true) end
    local p, _, rp, x, y = f:GetPoint()
    self.db.point = { p, "UIParent", rp, x, y }
    if self.PlaceBrowser then self:PlaceBrowser() end
  end)
  f:SetScript("OnMouseUp", function(_, button)
    if button == "RightButton" then
      if self.ToggleOptions then self:ToggleOptions() end
    end
  end)
  -- (no tooltip of its own: the first-time setup says right-click opens the options)

  local acc = 0
  f:SetScript("OnUpdate", function(_, elapsed)
    scrollLine(f.title, elapsed)
    scrollLine(f.artist, elapsed)
    if f.seeking or f.seekHover then  -- every frame, so the bar and tooltip keep up with the mouse
      self:UpdateProgress()
      f.seekTip()
    end
    -- (every frame; a mistake here would repeat every frame, so it's said once and stops)
    if (f.peekLayout or f.popVolume) and not f.hoverFailed then
      local ok, err = pcall(function()
        if f.peekLayout then self:Peek(elapsed) end
        if f.popVolume then self:VolumePop(elapsed) end
      end)
      if not ok then
        f.hoverFailed = true
        self:Print("the player's hover hit an error (please report it): " .. tostring(err))
      end
    end
    if f.eq:IsShown() and not f.eqFailed then
      local ok, err = pcall(self.AnimateEq, self, elapsed)
      if not ok then
        f.eqFailed = true
        self:Print("the equalizer hit an error (please report it): " .. tostring(err))
      end
    end
    acc = acc + elapsed
    if acc < 0.1 then return end
    acc = 0
    self:UpdateProgress()
    if f.statusShown then self:RefreshWidget() end  -- "Connecting..." turns into advice after a while
  end)

  local ev = CreateFrame("Frame")
  pcall(ev.RegisterEvent, ev, "DISPLAY_SIZE_CHANGED")
  pcall(ev.RegisterEvent, ev, "UI_SCALE_CHANGED")
  ev:SetScript("OnEvent", function()
    JB.UI.Skin(f, "bar", self.db.bgAlpha or 0.88)   -- hairlines stay one pixel
    -- the browser's kept tabs were drawn for the old scale: fetch them afresh when next opened
    self.tabLists = {}
    if self.LayoutList then self:LayoutList() end
    self:Send("H")  -- new pixels per unit: the companion redraws the text to stay sharp
  end)

  self:ApplyLook()
end

function JB:ShowArt(a, paths, sizes)
  local f = self.widget
  if not f or a ~= self.state.art then return end
  local ppu = self:PPU100() / 100
  f.coverPath, f.coverPx, f.coverHeld = paths[1], sizes[1][1], nil
  f.cover:SetTexture(paths[1])
  f.cover:SetTexCoord(0, 1, 0, 1)
  for i, line in ipairs({ f.title, f.artist }) do
    local w, h = sizes[i + 1][1] / ppu, sizes[i + 1][2] / ppu
    line.tex:SetTexture(paths[i + 1])
    line.tex:SetSize(w, h)
    line.width, line.offset, line.phase, line.timer = w, 0, "hold", 0
    line.tex:SetPoint("LEFT", line, "LEFT", 0, 0)
  end
  f.shownArt = a
  self:RefreshWidget()
end

-- The equalizer: bars in the accent colour that dance while music plays and settle when it
-- stops. Made up: the game can't hear the music, only whether it's playing.
function JB:LayoutEq(size)
  local eq = self.widget.eq
  local n = size >= 100 and 9 or (size >= 30 and 5 or 4)
  local pad = math.floor(size * 0.16 + 0.5)
  local w = (size - 2 * pad) / (n + (n - 1) * 0.5)   -- (gaps half a bar wide)
  eq.n, eq.pad, eq.inner = n, pad, size - 2 * pad
  for i = 1, math.max(n, #eq.bars) do
    local b = eq.bars[i]
    if not b and i <= n then
      b = eq:CreateTexture(nil, "ARTWORK")
      b.level, b.target, b.timer = 0.1, 0.1, 0
      eq.bars[i] = b
    end
    if b then
      b:SetShown(i <= n)
      b:ClearAllPoints()
      b:SetPoint("BOTTOMLEFT", eq, "BOTTOMLEFT", pad + (i - 1) * w * 1.5, pad)
      b:SetWidth(w)
      b:SetHeight(math.max(1, b.level * eq.inner))
      -- (a hump: the middle bars reach higher)
      b.reach = 0.7 + 0.3 * math.sin(math.pi * (i - 0.5) / n)
    end
  end
  self:PaintEq()
end

function JB:PaintEq()
  local eq, r, g, b = self.widget.eq, self:Accent()
  local still = self.widget.statusShown and true or false   -- (nothing to show: grey, like the cover would be)
  eq.grey = still
  for i = 1, eq.n or 0 do
    if still then eq.bars[i]:SetColorTexture(0.45, 0.45, 0.47, 1) else eq.bars[i]:SetColorTexture(r, g, b, 1) end
  end
end

function JB:AnimateEq(elapsed)
  local eq, s = self.widget.eq, self.state
  local dancing = s.playing and not self.widget.statusShown
  local still = self.widget.statusShown and true or false
  if eq.grey ~= still then eq.grey = still; self:PaintEq() end
  for i = 1, eq.n or 0 do
    local b = eq.bars[i]
    if dancing then
      b.timer = b.timer - elapsed
      if b.timer <= 0 then
        b.target = (0.2 + 0.8 * math.random() ^ 0.7) * b.reach
        b.timer = 0.09 + math.random() * 0.16
      end
    else
      b.target = 0.08
    end
    local speed = dancing and 16 or 5
    b.level = b.level + (b.target - b.level) * math.min(1, elapsed * speed)
    b:SetHeight(math.max(1, b.level * eq.inner))
  end
end

local function statusText(s)
  if s.exhausted then
    return "Type /reload to keep it live", "Cassette has used its files for this session"
  end
  if not s.connected then
    -- (outside WoW Forever, an app before 0.4.0 can't answer: the second line says which one)
    if s.everConnected then
      return "Companion isn't answering",
        JB.isForever and "Is the Cassette companion still running?" or "Is it running? (0.4.0 or newer)"
    end
    if GetTime() - JB.startTime < 15 then return "Connecting to Cassette...", "" end
    return "Start the Cassette companion",
      JB.isForever and "then /reload if WoW was already open" or "(0.4.0 or newer), then /reload"
  end
  if not JB:AppFollowsMusicApp() then
    return "Update the Cassette app", ("to use it with %s"):format(JB:MusicName())
  end
  if not s.available then return ("%s isn't open"):format(JB:MusicName()), "Press play to open it" end
  if s.art == 0 then return "Nothing playing", "" end
  if not JB.widget.shownArt then return "Loading...", "" end
  return nil
end

-- The app on the PC passes seeking on from 0.3.0 (updates.py's code: major x 1024 + minor x 32 + patch).
JB.SEEKS = 3 * 32

-- true when the app on the PC is known to be too old to seek
function JB:SeekNeedsUpdate()
  local s = self.state
  return s.appOld or (s.appCode ~= nil and s.appCode < self.SEEKS)
end

function JB:CanSeek()
  local f, s = self.widget, self.state
  return f ~= nil and s.duration > 0 and not f.statusShown and not self:SeekNeedsUpdate()
end

-- Whole seconds into the song under the mouse, on the progress bar. Not the very end: that would
-- skip to the next song.
function JB:SeekTarget()
  local f, s = self.widget, self.state
  local left, w = f.seek:GetLeft(), f.seek:GetWidth()
  local x = GetCursorPosition() / f.seek:GetEffectiveScale()
  local frac = (left and w and w > 0) and math.max(0, math.min(1, (x - left) / w)) or 0
  return math.max(0, math.min(math.floor(frac * s.duration), math.floor(s.duration) - 1))
end

function JB:UpdateProgress()
  local f, s = self.widget, self.state
  if not f then return end
  if f.seeking and not self:CanSeek() then f.seeking = false end
  if s.duration > 0 and not f.statusShown then
    local pos = f.seeking and self:SeekTarget() or self:Position()
    f.time:SetText(clock(pos) .. " / " .. clock(s.duration))
    f.bar:SetWidth(math.max(0.01, f.barBg:GetWidth() * math.min(1, pos / s.duration)))
  else
    f.time:SetText("")
    f.bar:SetWidth(0.01)
  end
end

function JB:RefreshWidget()
  local f, s = self.widget, self.state
  if not f then return end
  f:SetShown(self.db.shown and not self.playerOutOfShot)   -- (the showcase's window pictures)
  local shows = f.layoutShows or {}
  local line1, line2 = statusText(s)
  f.statusShown = line1 ~= nil
  f.status:SetText(line1 or "")
  f.sub:SetText(shows.artist and line2 or "")
  f.title:SetShown(not line1)
  f.artist:SetShown(not line1 and shows.artist == true)
  if line1 and not f.shownArt then f.cover:SetColorTexture(0.15, 0.15, 0.17, 1) end
  f.cover:SetDesaturated(line1 ~= nil)
  f.play.icon:SetTexture(M .. (s.playing and "pause" or "play"))
  local eq = self.db.coverEq == true
  f.cover:SetShown(not eq)
  f.eq:SetShown(eq)
  local heart = shows.like and self.db.showLike ~= false and self:IsSpotify() and not line1
  f.like:SetShown(heart and true or false)
  if f.titleW then f.title:SetWidth(f.titleW - (heart and shows.like or 0)) end
  if heart then
    f.like.icon:SetTexture(M .. (s.like == 2 and "liked" or "heart"))
    f.like:SetAlpha((s.like == 0 or self:LikeBlocked()) and 0.4 or 1)
    f.like:Paint()
  end
  f.shuffle:Paint()
  f.shuffle:SetAlpha(self:CanShuffle() and 1 or 0.35)   -- YouTube Music: can't be shuffled from here
  f.volText:SetText(s.volume .. "%")
  f.speaker.icon:SetTexture(M .. (s.muted and "muted" or "speaker"))
  if s.muted then
    f.volText:SetTextColor(self:Colour("faint"))   -- (the speaker's cross says it's muted)
  elseif self.ducked then
    f.volText:SetTextColor(0.71, 0.55, 1)   -- Spoken's purple: dipped while it reads
  else
    f.volText:SetTextColor(self:Colour("icon"))
  end
  f.volInline:Paint()
  if f.volPop:IsShown() then f.volPop.slider:Paint() end
  f.volPop.text:SetText(f.volText:GetText())
  f.volPop.text:SetTextColor(f.volText:GetTextColor())
  if self.RefreshSetup then self:RefreshSetup() end
  if self.RefreshOptionsStatus then self:RefreshOptionsStatus() end
  self:UpdateProgress()
end
