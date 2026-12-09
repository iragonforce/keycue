-- Keycue: physical modifier layers, verified on tensor.
-- Read-only input events. Never consumes bindings or writes HID.
-- Physical keycodes reflect the configured altwin:swap_alt_win layout.

if _G.__keycue_hook then
    error("Keycue listener already registered")
end

local MODIFIER_KEYS = {
    [64] = "SUPER",
    [50] = "SHIFT",
    [37] = "CTRL",
    [133] = "ALT",
}

local state = {
    held = false,
    suppressed = false,
    pressed = {},
}
_G.__keycue_hook = state

local function emit(name)
    hl.dispatch(hl.dsp.event("keycue:" .. name))
end

local function active_layer()
    local parts = { "SUPER" }
    for _, name in ipairs({ "SHIFT", "CTRL", "ALT" }) do
        if state.pressed[name] then
            parts[#parts + 1] = name
        end
    end
    return table.concat(parts, "+")
end

local function update_layer()
    if state.held and not state.suppressed then
        emit("layer:" .. active_layer())
    end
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
    state.pressed = {}
    _G.__keycue_hook = nil
end

state.key_sub = hl.on("input.keyboard.key", function(code, _, event_state)
    if event_state == 2 then return end

    local kind = MODIFIER_KEYS[code]

    if kind then
        if event_state == 1 then
            state.pressed[kind] = true

            if kind == "SUPER" and not state.held then
                state.held = true
                state.suppressed = false
                emit("down")
            end

            update_layer()

        elseif event_state == 0 then
            state.pressed[kind] = nil

            if kind == "SUPER" and state.held then
                state.held = false
                state.suppressed = false
                emit("up")
            else
                update_layer()
            end
        end

    elseif event_state == 1 and state.held and not state.suppressed then
        -- An ordinary shortcut key cancels the overlay, without consuming it.
        state.suppressed = true
        emit("cancel")
    end
end)

state.unload_sub = hl.on("config.unload", function()
    if state.held then emit("up") end
end)

return state
