-- Game -> PC: short messages drawn as a one-pixel-high line in the screen's top-left corner, for
-- a moment, which the companion reads off the screen about 20 times a second.
--
-- Each pixel's colour channels are fully on or off (3 bits a pixel). Pixels 1-2 are markers
-- (cyan, yellow), then the bytes: sequence number, length, checksum, data. The checksum is
-- sequence, length and data bytes, each weighted by position, mod 255: any one wrong bit
-- changes it. (In-game tests showed single pixels land exactly where they're put.)
--
-- Data: seven 16-bit numbers (high byte first) - the time (time() mod 65536), the session
-- number, and where the addon is in the file pools: next mail, record, art and view, then the
-- widget's screen pixels per UI unit x100 - followed by the command as text ("N", "PL 12 3",
-- "FD linkin park"). A click is about 45 pixels long; it shows for 0.15 s.
--
-- The companion drops messages older than a few seconds (drawn while WoW was covered). The time
-- and mail number also anchor the addon's reading pace (Live.lua), so the companion knows where
-- it is reading without being told again.

local _, JB = ...

local MAXLEN = 120  -- bytes of data
local MAXSQ = 2 + math.ceil((24 + 8 * MAXLEN) / 3)
local strip, pixels, unit, seq, shownCount = nil, {}, 1, 0, 0
local queue, showing, gen = {}, false, 0
local offhandHooked = false

-- Supported strip positions in auto-fallback order (bottom-left is tried second since top
-- corners are most often covered by HUD/FPS overlays).
JB.STRIP_POSITIONS = {
  { "topleft",      "Top-left" },
  { "bottomleft",   "Bottom-left" },
  { "bottomright",  "Bottom-right" },
  { "topright",     "Top-right" },
  { "topcenter",    "Top-center" },
  { "bottomcenter", "Bottom-center" },
}
local POS_INDEX = {}
for i, p in ipairs(JB.STRIP_POSITIONS) do POS_INDEX[p[1]] = i end
local autoPos = nil   -- active concrete position while db.stripPosition == "auto"

function JB:StripPosition()
  local pos = self.db and self.db.stripPosition
  if pos == "auto" or (pos and POS_INDEX[pos]) then return pos end
  return "auto"
end

function JB:ActiveStripPosition()
  local pos = self:StripPosition()
  if pos ~= "auto" then return pos end
  if not self.db then return "topleft" end
  if not autoPos or not POS_INDEX[autoPos] then
    local last = self.db.stripLastGood
    autoPos = (last and POS_INDEX[last]) and last or "topleft"
  end
  return autoPos
end

function JB:NoteStripGood()
  if not self.db then return end
  self.db.stripLastGood = self:ActiveStripPosition()
end

local function offhandAPI()
  local oh = _G.Offhand
  if type(oh) == "table" and type(oh.API) == "table" then return oh.API end
end

local function coversTopLeft(x, y, w, h, ph, needW)
  return type(x) == "number" and type(y) == "number"
    and type(w) == "number" and type(h) == "number"
    and w >= needW and h >= 1
    and x <= 0 and x + w >= needW
    and y < ph and y + h >= ph
end

local function toTopDownRect(x, y, w, h, pw, ph)
  if type(x) ~= "number" or type(y) ~= "number" or type(w) ~= "number" or type(h) ~= "number" then
    return nil
  end
  if w <= 0 or h <= 0 then return nil end
  local rx = math.floor(x + 0.5)
  local ry = math.floor(ph - (y + h) + 0.5)
  local rw = math.floor(w + 0.5)
  local rh = math.floor(h + 0.5)
  if rx < 0 or ry < 0 or rw <= 0 or rh <= 0 then return nil end
  if pw and rx + rw > pw then rw = pw - rx end
  if ry + rh > ph then rh = ph - ry end
  if rw <= 0 or rh <= 0 then return nil end
  return rx, ry, rw, rh
end

-- True window height in physical pixels and the active visible rectangle (rx, ry, rw, rh) in
-- top-down physical client pixels. Normally (0, 0, pw, ph). When Offhand spans WoW across
-- asymmetrical monitors, (0, 0) can fall in unmonitored void or a SetWindowRgn cutout (and
-- Classic clients may report stale GetPhysicalScreenSize() after an external resize), so pick
-- the visible Offhand region covering (0, 0), or Mainhand's rect when (0, 0) isn't covered,
-- keeping all 6 edge/corner presets inside a visible monitor region.
local function screenMetrics()
  local physW, physH = GetPhysicalScreenSize()
  local h = (physH and physH > 0) and physH or 768
  local w = (physW and physW > 0) and physW or 0
  local api = offhandAPI()
  if not api or type(api.GetViewportMetrics) ~= "function" then return h, 0, 0, w, h end
  local ok, m = pcall(api.GetViewportMetrics)
  if not ok or type(m) ~= "table" or not m.isSpanned then return h, 0, 0, w, h end
  local ph = (type(m.physicalHeight) == "number" and m.physicalHeight > 0) and m.physicalHeight or h
  local pw = (type(m.physicalWidth) == "number" and m.physicalWidth > 0) and m.physicalWidth or (w > 0 and w or nil)
  local needW = pw and math.min(MAXSQ, pw) or MAXSQ
  if coversTopLeft(m.gamePixelLeft, m.gamePixelBottom, m.gamePixelWidth, m.gamePixelHeight, ph, needW) then
    local rx, ry, rw, rh = toTopDownRect(m.gamePixelLeft, m.gamePixelBottom, m.gamePixelWidth, m.gamePixelHeight, pw, ph)
    if rx then return ph, rx, ry, rw, rh end
  end
  if coversTopLeft(m.workspacePixelLeft, m.workspacePixelBottom, m.workspacePixelWidth, m.workspacePixelHeight, ph, needW) then
    local rx, ry, rw, rh = toTopDownRect(m.workspacePixelLeft, m.workspacePixelBottom, m.workspacePixelWidth, m.workspacePixelHeight, pw, ph)
    if rx then return ph, rx, ry, rw, rh end
  end
  if type(m.workspaceRegions) == "table" then
    for _, r in ipairs(m.workspaceRegions) do
      if type(r) == "table" then
        local x, y = r.pixelX or r.pixelLeft, r.pixelY or r.pixelBottom
        if coversTopLeft(x, y, r.pixelWidth, r.pixelHeight, ph, needW) then
          local rx, ry, rw, rh = toTopDownRect(x, y, r.pixelWidth, r.pixelHeight, pw, ph)
          if rx then return ph, rx, ry, rw, rh end
        end
      end
    end
  end
  local rx, ry, rw, rh = toTopDownRect(m.gamePixelLeft, m.gamePixelBottom, m.gamePixelWidth, m.gamePixelHeight, pw, ph)
  if rx then return ph, rx, ry, rw, rh end
  return ph, 0, 0, pw or 0, ph
end

-- Exact physical top-down client origin (ox, oy) for a preset within (rx, ry, rw, rh).
-- Independent of message length so the companion grabs MAXSQ pixels starting at (ox, oy).
local function stripOrigin(pos, rx, ry, rw, rh)
  local bottom = (pos == "bottomleft" or pos == "bottomright" or pos == "bottomcenter")
  local oy = bottom and (ry + math.max(1, rh) - 1) or ry
  if not rw or rw <= 0 then return rx, oy end
  local stripW = math.min(MAXSQ, rw)
  if pos == "topright" or pos == "bottomright" then
    return rx + rw - stripW, oy
  elseif pos == "topcenter" or pos == "bottomcenter" then
    return rx + math.floor((rw - stripW) / 2), oy
  end
  return rx, oy
end

local function place()
  if not offhandHooked then
    local api = offhandAPI()
    if api and type(api.RegisterWorkspaceGeometryCallback) == "function" then
      if pcall(api.RegisterWorkspaceGeometryCallback, "Cassette", place) then
        offhandHooked = true
      end
    end
  end
  if not strip then return end
  local h, rx, ry, rw, rh = screenMetrics()
  local ox, oy = stripOrigin(JB:ActiveStripPosition(), rx, ry, rw, rh)
  unit = 768 / h   -- one screen pixel, in the strip's units
  strip:ClearAllPoints()
  strip:SetPoint("TOPLEFT", nil, "TOPLEFT", ox * unit, -oy * unit)
  for i, t in ipairs(pixels) do
    t:ClearAllPoints()
    t:SetPoint("TOPLEFT", strip, "TOPLEFT", (i - 1) * unit, 0)
    t:SetSize(unit, unit)
  end
  if shownCount > 0 then strip:SetSize(shownCount * unit, unit) end
end
JB.PlaceStrip = place

function JB:SetStripPosition(pos)
  if pos ~= "auto" and not POS_INDEX[pos] then return end
  if self.db then self.db.stripPosition = pos end
  if pos == "auto" then
    local last = self.db and self.db.stripLastGood
    autoPos = (last and POS_INDEX[last]) and last or "topleft"
  end
  place()
  if self.Log then self:Log("strip position set to %s (active: %s)", pos, self:ActiveStripPosition()) end
  if self.Send then self:Send("H") end
  if self.PollFast then self:PollFast(4) end
end

function JB:CycleStripPosition()
  if self:StripPosition() ~= "auto" then return nil end
  local cur = self:ActiveStripPosition()
  local nextIdx = (POS_INDEX[cur] % #self.STRIP_POSITIONS) + 1
  autoPos = self.STRIP_POSITIONS[nextIdx][1]
  place()
  if self.Log then self:Log("strip position -> %s (auto fallback)", autoPos) end
  return autoPos
end

local function draw(data)
  if not strip then
    strip = CreateFrame("Frame", "CassetteStrip", nil) -- no parent: ignores UI scale, stays when the UI is hidden
    strip:SetFrameStrata("TOOLTIP")
    strip:SetFrameLevel(10000)
    strip:SetScale(1)
  end
  seq = (seq + 1) % 256
  local sum = (seq * 1 + #data * 2) % 255
  for i, b in ipairs(data) do sum = (sum + b * (i + 2)) % 255 end
  local bytes = { seq, #data, sum }
  for _, b in ipairs(data) do bytes[#bytes + 1] = b end
  local bits = {}
  for _, b in ipairs(bytes) do
    for j = 7, 0, -1 do bits[#bits + 1] = math.floor(b / 2 ^ j) % 2 end
  end
  local count = 2 + math.ceil(#bits / 3)
  for i = #pixels + 1, count do
    pixels[i] = strip:CreateTexture(nil, "OVERLAY", nil, 7)
  end
  shownCount = count
  place()
  pixels[1]:SetColorTexture(0, 1, 1, 1)
  pixels[2]:SetColorTexture(1, 1, 0, 1)
  pixels[1]:Show()
  pixels[2]:Show()
  for i = 3, count do
    local k = (i - 3) * 3
    pixels[i]:SetColorTexture(bits[k + 1] or 0, bits[k + 2] or 0, bits[k + 3] or 0, 1)
    pixels[i]:Show()
  end
  for i = count + 1, #pixels do pixels[i]:Hide() end
  strip:Show()
end

-- Shows queued messages one after another, each long enough to be read (the companion looks
-- every 0.05 s), then hides the line.
local function pump()
  gen = gen + 1
  local mine = gen
  if #queue == 0 then
    showing = false
    C_Timer.After(0.05, function()
      if gen == mine and strip then strip:Hide() end
    end)
    return
  end
  showing = true
  draw(table.remove(queue, 1))
  C_Timer.After(0.15, pump)
end

function JB:PPU100()
  local h = screenMetrics()
  local scale = (self.widget and self.widget:GetEffectiveScale()) or UIParent:GetEffectiveScale()
  return math.floor(scale * h / 768 * 100 + 0.5)
end

local function u16(list, v)
  v = math.floor(v) % 65536
  list[#list + 1] = math.floor(v / 256)
  list[#list + 1] = v % 256
end

function JB:Send(cmd, arg)
  local now = time()
  local data = {}
  for _, v in ipairs({ now, self.nonce, self.mailCursor, self.nextRecord, self.nextArt, self.nextView, self:PPU100() }) do
    u16(data, v)
  end
  local text = cmd .. (arg and (" " .. arg) or "")
  for i = 1, math.min(#text, MAXLEN - #data) do data[#data + 1] = text:byte(i) end
  if #queue >= 20 then table.remove(queue, 1) end
  queue[#queue + 1] = data
  self.lastSent = GetTime()
  self.anchorMail, self.anchorTime = self.mailCursor, now   -- the reading pace counts from here
  if not showing then pump() end
end

local ev = CreateFrame("Frame")
pcall(ev.RegisterEvent, ev, "DISPLAY_SIZE_CHANGED")
pcall(ev.RegisterEvent, ev, "UI_SCALE_CHANGED")
pcall(ev.RegisterEvent, ev, "PLAYER_ENTERING_WORLD")
ev:SetScript("OnEvent", function() place() end)
