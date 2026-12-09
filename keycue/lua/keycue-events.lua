-- Keycue experimental Super hold/release bridge for Hyprland 0.57 Lua.
-- Import once from the authoritative ops-managed hyprland.lua only after review.
-- Emits *only* keycue state via socket2; no key text, keycodes or timestamps.
-- Never consumes bindings or executes external commands.
local held = false
local suppressed = false

local function is_super_down()
    -- This checks effective keysyms (important with altwin:swap_alt_win).
    return hl.is_key_down("Super_L") or hl.is_key_down("Super_R")
end

hl.on("input.keyboard.key", function(_keycode, _time, state)
    if state == 2 then return end -- ignore autorepeat
    local ok, down = pcall(is_super_down)
    if not ok then return end -- fail closed if runtime lacks API

    if down ~= held then
        held = down
        suppressed = false
        hl.dispatch(hl.dsp.event(down and "keycue:down" or "keycue:up"))
    elseif down and state == 1 and not suppressed then
        -- Another key was pressed while Super was held: do not reveal during
        -- shortcut execution.  This emits no key identity.
        suppressed = true
        hl.dispatch(hl.dsp.event("keycue:cancel"))
    end
end)

hl.on("config.unload", function()
    if held then hl.dispatch(hl.dsp.event("keycue:up")) end
end)
