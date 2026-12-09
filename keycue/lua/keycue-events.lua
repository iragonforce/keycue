-- Keycue: reversible, non-consuming Super-key listener.
-- XKB keycode 64 was measured on tensor with altwin:swap_alt_win.
-- No HID access, external commands, or binding modifications.

if _G.__keycue_hook then
    error("Keycue listener already registered")
end

local SUPER_KEYCODE = 64
local state = {
    held = false,
    suppressed = false,
}
_G.__keycue_hook = state

local function emit(name)
    hl.dispatch(hl.dsp.event("keycue:" .. name))
end

function state.stop()
    if state.key_sub then
        state.key_sub:remove()
        state.key_sub = nil
    end
    if state.unload_sub then
        state.unload_sub:remove()
        state.unload_sub = nil
    end
    if state.held then emit("up") end
    state.held = false
    state.suppressed = false
    _G.__keycue_hook = nil
end

state.key_sub = hl.on("input.keyboard.key", function(keycode, _, event_state)
    if event_state == 2 then return end

    if keycode == SUPER_KEYCODE then
        if event_state == 1 and not state.held then
            state.held = true
            state.suppressed = false
            emit("down")
        elseif event_state == 0 and state.held then
            state.held = false
            state.suppressed = false
            emit("up")
        end
    elseif event_state == 1 and state.held and not state.suppressed then
        state.suppressed = true
        emit("cancel")
    end
end)

state.unload_sub = hl.on("config.unload", function()
    if state.held then emit("up") end
end)

return state
