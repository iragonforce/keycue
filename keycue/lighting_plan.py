"""Pure K2 RGB frame planning from the same live Keycue snapshot.

IMPORTANT: no device imports, HID transports, background writers, or USB
commands in this module. Stock K2 V2 feature-report persistence is unverified.
"""
from __future__ import annotations

from .keymap import KEY_INDICES, packet_position

MODIFIERS = ("SUPER", "SHIFT", "CTRL", "ALT")
EXTRA = ("SHIFT", "CTRL", "ALT")
KEY_ALIAS = {
    " ": "SPACE", "SPACE": "SPACE", "SPACEBAR": "SPACE",
    "/": "SLASH", "\\": "BACKSLASH", ".": "DOT", ",": "COMMA",
    "-": "MINUS", "=": "EQUAL", "[": "LBRACKET", "]": "RBRACKET",
    ";": "SEMICOLON", "'": "APOSTROPHE", "`": "GRAVE",
    "ESCAPE": "ESC", "RETURN": "ENTER", "BACKSPACE": "BACKSPACE",
    "PAGEUP": "PGUP", "PAGEDOWN": "PGDN", "DEL": "DELETE",
    "UP": "UP", "DOWN": "DOWN", "LEFT": "LEFT", "RIGHT": "RIGHT",
}


def key_from_shortcut(value: str) -> str | None:
    """Map explicit shortcut's final key to a K2 LED; never guess chords."""
    if not isinstance(value, str) or not value:
        return None
    # Multiple-step bindings cannot be represented by a single physical LED.
    if " " in value.strip() and not value.strip().upper().endswith("+SPACE"):
        return None
    raw = value.upper().split("+")[-1].strip()
    if not raw:
        return None
    key = KEY_ALIAS.get(raw, raw)
    if key in ("CTRL", "CONTROL", "SHIFT", "ALT", "SUPER", "CMD", "META"):
        return None
    return key if key in KEY_INDICES else None


def shortcut_modifiers(value: str) -> frozenset[str]:
    aliases = {"CONTROL": "CTRL", "CMD": "SUPER", "META": "SUPER", "WIN": "SUPER"}
    words = value.upper().split("+")[:-1]
    return frozenset(aliases.get(w.strip(), w.strip()) for w in words
                     if aliases.get(w.strip(), w.strip()) in MODIFIERS)


def plan_lighting_layers(groups: list[dict], scope: str) -> dict:
    """Return all modifier states as virtual frames, with no hardware side effects.

    Desktop: exact SUPER(+...) match. App: holding SUPER is the overlay trigger,
    so the base panel lists *all* app shortcuts. With extra modifiers held,
    only app bindings with those exact modifiers stay bright. Super-only app
    shortcuts, if any, are part of the base-layer preview.
    """
    app_scope = scope == "application"
    items = [item for group in groups for item in group.get("items", [])
             if isinstance(item, dict) and isinstance(item.get("shortcut"), str)]
    all_keys = set()
    parsed = []
    skipped = 0
    for item in items:
        value = item["shortcut"]
        key = key_from_shortcut(value)
        if key is None:
            skipped += 1
            continue
        all_keys.add(key)
        parsed.append((key, shortcut_modifiers(value)))
    layers = {}
    for mask in range(8):
        extra = frozenset(EXTRA[i] for i in range(3) if mask & (1 << i))
        layer_id = "+".join(("SUPER", *(m for m in EXTRA if m in extra)))
        if app_scope:
            bright = {key for key, mods in parsed if not extra or
                      (mods - {"SUPER"}) == extra}
        else:
            bright = {key for key, mods in parsed if mods == extra | {"SUPER"}}
        dim = all_keys - bright
        # Full 84-LED frame ready for a future *verified volatile* transport.
        led_rgb = {
            str(packet_position(key)):
                ("#FFFFFF" if key in bright else
                 "#161616" if key in dim else "#000000")
            for key in KEY_INDICES
        }
        layers[layer_id] = {
            "bright": sorted(bright), "dim": sorted(dim),
            "led_positions": {key: packet_position(key) for key in sorted(bright)},
            "led_rgb": led_rgb,
            "bright_count": len(bright), "unmapped_count": skipped,
        }
    return {
        "mode": "virtual-only", "hardware_write_enabled": False,
        "warning": "K2 V2 RAM-only RGB protocol not validated; do not stream feature reports.",
        "layers": layers,
    }
