"""Read-only app shortcut providers. No action arguments leave the provider.

Each provider reads the current app's effective configuration on demand.
Applications without a supported inspection interface return no entries.
"""
from __future__ import annotations

import re
import subprocess
from .layers import MODIFIER_ORDER
from .zen_profile import ZEN_CLASSES, discover_zen_shortcuts

GHOSTTY_CLASSES = frozenset({"com.mitchellh.ghostty", "ghostty"})
ALIASES = {
    "super": "SUPER", "cmd": "SUPER", "command": "SUPER", "meta": "SUPER",
    "ctrl": "CTRL", "control": "CTRL", "shift": "SHIFT",
    "alt": "ALT", "option": "ALT", "opt": "ALT",
}
KEYS = {
    "space": "SPACE", "page_up": "PGUP", "page_down": "PGDN",
    "escape": "ESC", "return": "ENTER", "backspace": "BACKSPACE",
    "left": "LEFT", "right": "RIGHT", "up": "UP", "down": "DOWN",
}


# Valid printable key names are not limited to the physical Keychron K2.
# This is an onscreen reference, not a hardware key mapper.
KEY_NAME = re.compile(r"[\w./,;=\[\]\-`']{1,40}", re.UNICODE)
BIND_PREFIXES = frozenset({"global", "all", "unconsumed", "performable"})


def _one_chord(chord: str) -> str | None:
    tokens = [part.strip().lower() for part in chord.split("+")]
    if not tokens or not all(tokens):
        return None
    raw_key = tokens.pop()
    if KEY_NAME.fullmatch(raw_key) is None:
        return None
    key = KEYS.get(raw_key, raw_key.upper())
    mods = [ALIASES.get(token) for token in tokens]
    if any(mod is None for mod in mods) or len(set(mods)) != len(mods):
        return None
    return "+".join([*(mod for mod in MODIFIER_ORDER if mod in mods), key])


def _shortcut(trigger: str) -> str | None:
    """Parse all reasonable Ghostty key names, including multi-stroke binds.

    The old implementation rejected keys outside KEY_INDICES (K2's 84 keys),
    even though the new CheatSheet no longer displays a physical keyboard.
    """
    trigger = trigger.strip().lower()
    if not trigger or len(trigger) > 160:
        return None
    while ":" in trigger:
        prefix, remainder = trigger.split(":", 1)
        if prefix not in BIND_PREFIXES:
            return None
        trigger = remainder
    chords = trigger.split(">")
    if not 1 <= len(chords) <= 4:
        return None
    parsed = [_one_chord(chord) for chord in chords]
    if any(chord is None for chord in parsed):
        return None
    return ">".join(parsed)


def _category(action: str) -> str:
    if "tab" in action:
        return "Tabs"
    if "split" in action:
        return "Splits"
    if "font" in action or "zoom" in action or "opacity" in action:
        return "Appearance"
    if "clipboard" in action or "selection" in action or "copy" in action or "paste" in action:
        return "Clipboard"
    if "scroll" in action or "page" in action:
        return "Navigation"
    if "window" in action or "surface" in action or "fullscreen" in action:
        return "Windows"
    return "Other"


def parse_ghostty_keybinds(output: str) -> list[dict]:
    """Parse effective Ghostty keybind listings; never expose action parameters."""
    parsed = {}
    for line in output.splitlines()[:500]:
        match = re.fullmatch(r"\s*keybind\s*=\s*(.*?)=(.*)", line)
        if not match:
            continue
        shortcut = _shortcut(match.group(1))
        raw = match.group(2).strip()
        action = raw.split(":", 1)[0]
        if not shortcut or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", action):
            continue
        if action in ("unbind", "ignore"):
            parsed.pop(shortcut, None)
            continue
        # No raw action params (text, command, files or paths) are displayed.
        if action == "text":
            label = "Send text"
        elif action in ("csi", "esc"):
            label = "Send escape sequence"
        else:
            label = action.replace("_", " ").capitalize()
        parsed[shortcut] = {
            "shortcut": shortcut,
            "action": label,
            "category": _category(action),
            "source": "Ghostty effective keybindings",
            "kind": "application-live",
        }
    return list(parsed.values())[:250]


def discover_app_shortcuts(window_class: str, pid: int = 0) -> list[dict]:
    if window_class.casefold() in ZEN_CLASSES:
        return discover_zen_shortcuts(pid)
    if window_class.casefold() not in GHOSTTY_CLASSES:
        return []
    try:
        result = subprocess.run(
            ["ghostty", "+list-keybinds", "--plain"],
            capture_output=True, text=True, check=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_ghostty_keybinds(result.stdout)
