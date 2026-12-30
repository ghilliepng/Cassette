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

-- True window height in physical pixels and the top-down client pixel origin (ox, oy) for the
-- strip. Normally (0, 0). When Offhand spans WoW across asymmetrical monitors, (0, 0) can fall
-- in unmonitored void or a SetWindowRgn cutout (and Classic clients may report stale
-- GetPhysicalScreenSize() after an external resize), so move the strip to Mainhand's top-left
-- whenever (0, 0) isn't covered by a visible Offhand region.
local function screenMetrics()
  local _, physH = GetPhysicalScreenSize()
  local h = (physH and physH > 0) and physH or 768
  local api = offhandAPI()
  if not api or type(api.GetViewportMetrics) ~= "function" then return h, 0, 0 end
  local ok, m = pcall(api.GetViewportMetrics)
  if not ok or type(m) ~= "table" or not m.isSpanned then return h, 0, 0 end
  local ph = (type(m.physicalHeight) == "number" and m.physicalHeight > 0) and m.physicalHeight or h
  local pw = (type(m.physicalWidth) == "number" and m.physicalWidth > 0) and m.physicalWidth or nil
  local needW = pw and math.min(MAXSQ, pw) or MAXSQ
  if coversTopLeft(m.gamePixelLeft, m.gamePixelBottom, m.gamePixelWidth, m.gamePixelHeight, ph, needW)
    or coversTopLeft(m.workspacePixelLeft, m.workspacePixelBottom, m.workspacePixelWidth, m.workspacePixelHeight, ph, needW) then
    return ph, 0, 0
  end
  if type(m.workspaceRegions) == "table" then
    for _, r in ipairs(m.workspaceRegions) do
      if type(r) == "table" and coversTopLeft(r.pixelX or r.pixelLeft, r.pixelY or r.pixelBottom, r.pixelWidth, r.pixelHeight, ph, needW) then
        return ph, 0, 0
      end
    end
  end
  local gx, gy, gw, gh = m.gamePixelLeft, m.gamePixelBottom, m.gamePixelWidth, m.gamePixelHeight
  if type(gx) == "number" and type(gy) == "number" and type(gw) == "number" and type(gh) == "number" and gw > 0 and gh > 0 then
    local ox = math.floor(gx + 0.5)
    local oy = math.floor(ph - (gy + gh) + 0.5)
    if ox >= 0 and oy >= 0 and (not pw or ox < pw) and oy < ph then
      return ph, ox, oy
    end
  end
  return ph, 0, 0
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
  local h, ox, oy = screenMetrics()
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
