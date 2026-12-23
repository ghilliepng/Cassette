-- Keybinds: the player's controls on keys, and the window that sets them (/tape keybinds, or
-- the options' Keybinds button).
--
-- They're WoW's own key bindings (Bindings.xml lists them), so WoW's Key Bindings page and this
-- window always agree. WoW allows each action two keys: the window shows both, a new key takes
-- the first one's place and keeps the second, and a right-click clears the first.
--
-- While it waits for a key, a frame over the window takes all of the keyboard. That frame is
-- only shown then, and every way out hides it: a key, Escape, a click, the window closing, the
-- interface hiding, a fight starting, an error.

local _, JB = ...

local UI = JB.UI

local BINDINGS = {   -- id (CASSETTE_<id> in Bindings.xml), name, what it does
  { "PLAYPAUSE", "Play / pause", function() JB:PlayPause() end },
  { "NEXT", "Next song", function() JB:NextSong() end },
  { "PREVIOUS", "Previous song", function() JB:PreviousSong() end },
  { "VOLUMEUP", "Volume up", function() JB:WheelVolume(1) end },
  { "VOLUMEDOWN", "Volume down", function() JB:WheelVolume(-1) end },
  { "MUTE", "Mute / unmute", function() JB:ToggleMute() end },
  { "SHUFFLE", "Shuffle on / off", function() JB:ToggleShuffle() end },
  { "LIKE", "Like / unlike song", function() JB:LikeSong() end },
  { "PLAYER", "Show / hide player", function() JB:ToggleShown() end },
  { "BROWSER", "Open / close browser", function() JB:OpenOrCloseBrowser() end },
}
JB.BINDINGS = BINDINGS

local RUN, LABELS = {}, {}
_G.BINDING_HEADER_CASSETTE = "Cassette"
for _, b in ipairs(BINDINGS) do
  LABELS[b[1]], RUN[b[1]] = b[2], b[3]
  _G["BINDING_NAME_CASSETTE_" .. b[1]] = b[2]
end

local function command(id) return "CASSETTE_" .. id end

-- A key was pressed (Bindings.xml). Nothing to control until the player is there.
function JB:RunBinding(id)
  if self.widget and RUN[id] then RUN[id]() end
end

function JB:BindingLabel(id) return LABELS[id] end

local function keyText(key)
  local text = GetBindingText and GetBindingText(key)
  return (text and text ~= "") and text or key
end

-- The key an action is on, as text, or nil.
function JB:BoundKey(id)
  local key = GetBindingKey and GetBindingKey(command(id))
  return key and keyText(key) or nil
end

-- What a binding is called: "Move Forward", or the spell or macro a key casts.
local function actionName(action)
  local name = _G["BINDING_NAME_" .. action]
  if name then return name end
  local kind, what = action:match("^(%u+) (.+)$")
  if kind == "CLICK" then return "a button of another addon" end
  if kind == "SPELL" or kind == "MACRO" or kind == "ITEM" then return what end
  return action
end

-- What a key does now, if it's something else than `action`; true second: an addon holds it
-- over the game's own bindings (so binding it may not take effect).
local function takenBy(key, action)
  if not GetBindingAction then return nil end
  local saved = GetBindingAction(key) or ""
  if saved ~= "" then return saved ~= action and saved or nil end
  local held = GetBindingAction(key, true) or ""
  if held ~= "" and held ~= action then return held, true end
end

local function inCombat() return InCombatLockdown and InCombatLockdown() end

--------------------------------------------------------------------------------
-- Changing WoW's bindings
--------------------------------------------------------------------------------

local function save()
  if SaveBindings and GetCurrentBindingSet then SaveBindings(GetCurrentBindingSet()) end
end

function JB:KeybindNote(text)
  local f = self.keybinds
  if f then f.note:SetText(text or "") end
end

local function refuse()
  JB:KeybindNote("You can't change keybinds in combat.")
  JB:Print("you can't change keybinds in combat.")
end

-- Put `key` on the action, in its first key's place (the second stays).
function JB:SetKeybind(id, key)
  if inCombat() then return refuse() end
  local action = command(id)
  local first, second = GetBindingKey(action)
  local old, held = takenBy(key, action)
  -- off, then on in order: WoW lists an action's keys in the order they're bound
  if first then SetBinding(first) end
  if second then SetBinding(second) end
  local ok = SetBinding(key, action)
  if not ok and first then SetBinding(first, action) end
  if second then SetBinding(second, action) end
  save()
  local note
  if not ok then
    note = ("WoW won't bind %s."):format(keyText(key))
  elseif held then
    note = ("%s is now %s. An addon also uses that key, so it may not work."):format(LABELS[id], keyText(key))
  else
    note = ("%s is now %s."):format(LABELS[id], keyText(key))
    if old and not GetBindingKey(old) then note = note .. (" %s has no key now."):format(actionName(old)) end
  end
  self:KeybindNote(note)
  self:RefreshKeybinds()
end

-- Clear the action's first key; a second one moves up, and stays until cleared too.
function JB:ClearKeybind(id)
  self:EndCapture()
  if inCombat() then return refuse() end
  local first, second = GetBindingKey(command(id))
  if not first then
    self:KeybindNote("")
    return
  end
  SetBinding(first)
  save()
  if second then
    self:KeybindNote(("%s: %s cleared. %s still works (right-click again to clear it)."):format(
      LABELS[id], keyText(first), keyText(second)))
  else
    self:KeybindNote(("%s: %s cleared."):format(LABELS[id], keyText(first)))
  end
  self:RefreshKeybinds()
end

--------------------------------------------------------------------------------
-- Waiting for a key
--------------------------------------------------------------------------------

function JB:StartCapture(id)
  self:EndCapture()
  if inCombat() then return refuse() end
  -- held: keys down (a held key mustn't confirm its own replacement); pending: a taken key,
  -- waiting to be pressed again
  self.capture = { id = id, held = {} }
  self.keybinds.capture:Show()
  self:KeybindNote(("Press a key for %s. Escape cancels."):format(LABELS[id]))
  self:RefreshKeybinds()
end

-- Always safe to call. The keyboard is let go first, before anything that could go wrong.
function JB:EndCapture()
  local f = self.keybinds
  if not f then return end
  local was = self.capture
  self.capture = nil
  f.capture:Hide()
  if was then
    self:KeybindNote("")
    self:RefreshKeybinds()
  end
end

-- The key or mouse button pressed, with its modifiers. `wheel`: it's the mouse wheel.
function JB:CaptureInput(key, wheel)
  local c = self.capture
  if not c then return end
  if inCombat() then
    self:EndCapture()
    return refuse()
  end
  local action = command(c.id)
  local first, second = GetBindingKey(action)
  if key == first or key == second then
    self:EndCapture()
    self:KeybindNote(("%s is already on %s."):format(LABELS[c.id], keyText(key)))
    return
  end
  if c.pending == key then
    -- one spin of the wheel is several notches: it takes another spin to confirm
    if wheel and GetTime() - c.askedAt < 0.5 then
      c.askedAt = GetTime()
      return
    end
  else
    local taken = takenBy(key, action)
    if taken then
      c.pending, c.askedAt = key, GetTime()
      self:KeybindNote(("%s already does this: %s. Press it again, or click the button, to use it for %s instead.")
        :format(keyText(key), actionName(taken), LABELS[c.id]))
      self:RefreshKeybinds()
      return
    end
  end
  local id = c.id
  self:EndCapture()
  self:SetKeybind(id, key)
end

-- "ALT-CTRL-SHIFT-X", in the order WoW writes them
local function chord(key)
  local mods = ""
  if IsAltKeyDown and IsAltKeyDown() then mods = "ALT-" end
  if IsControlKeyDown and IsControlKeyDown() then mods = mods .. "CTRL-" end
  if IsShiftKeyDown and IsShiftKeyDown() then mods = mods .. "SHIFT-" end
  if IsMetaKeyDown and IsMetaKeyDown() then mods = mods .. "META-" end
  return mods .. key
end

local IGNORED = { UNKNOWN = true }   -- and the modifiers on their own
for _, m in ipairs({ "ALT", "CTRL", "SHIFT", "META" }) do
  IGNORED[m], IGNORED["L" .. m], IGNORED["R" .. m] = true, true, true
end

-- A handler for the frame taking the keys: an error there must not leave the keyboard taken.
local function guarded(fn)
  return function(_, ...)
    local ok, err = pcall(fn, ...)
    if not ok then
      pcall(JB.EndCapture, JB)
      if JB.keybinds then JB.keybinds.capture:Hide() end
      JB:Print("the keybinds hit an error (please report it): " .. tostring(err))
    end
  end
end

local function onKeyDown(key)
  local c = JB.capture
  if not c or c.held[key] then return end
  c.held[key] = true
  if key == "ESCAPE" then
    JB:EndCapture()
  elseif not IGNORED[key] then
    JB:CaptureInput(chord(key))
  end
end

local function onKeyUp(key)
  if JB.capture then JB.capture.held[key] = nil end
end

local function rowUnderMouse()
  for _, row in ipairs(JB.keybinds.rows) do
    if row.button:IsMouseOver() then return row end
  end
end

-- Left and right can't be bound (they turn the camera). Left: confirms on the row's own button,
-- starts another row's, or cancels. Right: clears the row being set.
local function onMouseDown(button)
  local c = JB.capture
  if not c then return end
  if button == "RightButton" then
    JB:ClearKeybind(c.id)
  elseif button == "LeftButton" then
    local row = rowUnderMouse()
    if row and row.id == c.id then
      if c.pending then JB:CaptureInput(c.pending) else JB:EndCapture() end
    elseif row then
      JB:StartCapture(row.id)
    else
      JB:EndCapture()
    end
  else
    local n = button == "MiddleButton" and "3" or button:match("^Button(%d+)$")
    if n then JB:CaptureInput(chord("BUTTON" .. n)) end
  end
end

local function onWheel(delta)
  JB:CaptureInput(chord(delta > 0 and "MOUSEWHEELUP" or "MOUSEWHEELDOWN"), true)
end

--------------------------------------------------------------------------------
-- The window
--------------------------------------------------------------------------------

local W, ROW, TOP, KEY_W = 400, 26, 82, 190
local KEY_CHARS = 28   -- what fits on a key button

function JB:CreateKeybinds()
  local rows = #BINDINGS
  local f = UI.Window("CassetteKeybinds", W, TOP + rows * ROW + 70, "Keybinds")
  self.keybinds = f

  local hint = UI.Text(f, 11, "dim")
  hint:SetPoint("TOPLEFT", 16, -40)
  hint:SetWidth(W - 32)
  hint:SetSpacing(3)
  hint:SetText("Click a key, then press the new one (mouse buttons and the wheel work too). "
    .. "Right-click clears it, Escape cancels.")

  f.rows = {}
  for i, b in ipairs(BINDINGS) do
    local id, y = b[1], -TOP - (i - 1) * ROW
    local name = UI.Text(f, 11.5)
    name:SetPoint("TOPLEFT", 16, y - 5)
    name:SetText(b[2])
    local key = UI.Button(f, "", KEY_W, function(_, button)
      if button == "RightButton" then self:ClearKeybind(id) else self:StartCapture(id) end
    end)
    key:Clicks("LeftButtonUp", "RightButtonUp")
    key:SetPoint("TOPRIGHT", -16, y)
    f.rows[i] = { id = id, name = name, button = key }
  end

  f.note = UI.Text(f, 11.5, "heading")
  f.note:SetPoint("TOPLEFT", 16, -TOP - rows * ROW - 10)
  f.note:SetWidth(W - 32)
  f.note:SetSpacing(3)

  -- over the whole window while waiting for a key; the close button stays above it
  local cap = CreateFrame("Frame", nil, f)
  f.capture = cap
  cap:Hide()
  cap:SetAllPoints(f)
  cap:SetFrameLevel(f:GetFrameLevel() + 10)
  f.close:SetFrameLevel(cap:GetFrameLevel() + 1)
  cap:EnableMouse(true)
  cap:EnableMouseWheel(true)
  cap:EnableKeyboard(true)   -- (shown, it takes every key: none goes on to the game)
  cap:SetScript("OnKeyDown", guarded(onKeyDown))
  cap:SetScript("OnKeyUp", guarded(onKeyUp))
  cap:SetScript("OnMouseDown", guarded(onMouseDown))
  cap:SetScript("OnMouseWheel", guarded(onWheel))
  cap:SetScript("OnHide", guarded(function() self:EndCapture() end))

  f:RegisterEvent("UPDATE_BINDINGS")        -- changed here, or on WoW's own page
  f:RegisterEvent("PLAYER_REGEN_DISABLED")  -- a fight: fired just before changes are blocked
  f:SetScript("OnEvent", function(_, event)
    if event == "PLAYER_REGEN_DISABLED" then
      if self.capture then
        self:EndCapture()
        self:KeybindNote("In a fight: keybinds can't be changed until it's over.")
      end
    else
      self:RefreshKeybinds()
    end
  end)
  f:SetScript("OnShow", function() self:RefreshKeybinds() end)
  f:SetScript("OnHide", function() self:EndCapture() end)
end

function JB:RefreshKeybinds()
  local f = self.keybinds
  if not f or not f:IsShown() then return end
  local c = self.capture
  for _, row in ipairs(f.rows) do
    local first, second = GetBindingKey(command(row.id))
    local label = first and keyText(first) or "Not set"
    if second then
      local both = label .. ", " .. keyText(second)
      label = #both <= KEY_CHARS and both or (label .. " (+1)")
    end
    if c and c.id == row.id then
      label = "Press a key..."
      if c.pending then
        label = "Replace with " .. keyText(c.pending) .. "?"
        if #label > KEY_CHARS then label = "Replace?" end   -- (the line below names the key)
      end
    end
    row.button.text:SetText(label)
    row.button.Paint()
  end
end

function JB:ShowKeybinds()
  if not self.keybinds then self:CreateKeybinds() end
  self:KeybindNote("")
  self.keybinds:Show()
  self:RefreshKeybinds()
end

function JB:ToggleKeybinds()
  if self.keybinds and self.keybinds:IsShown() then
    self.keybinds:Hide()
  else
    self:ShowKeybinds()
  end
end
