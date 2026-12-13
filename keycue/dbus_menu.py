"""Read explicit shortcut properties from a focused app's D-BusMenu.

Best-effort optional standard adapter. GTK org.gtk.Actions.List() does not
include accelerator metadata and is intentionally *not* treated as a shortcut.
No D-Bus methods that invoke application actions are called.
"""
from __future__ import annotations

import re
import time
from xml.etree import ElementTree


def normalize_accelerator(parts: list[str]) -> str | None:
    if not isinstance(parts, (list, tuple)) or not parts:
        return None
    aliases = {
        "control": "CTRL", "ctrl": "CTRL", "primary": "CTRL",
        "shift": "SHIFT", "alt": "ALT", "mod1": "ALT",
        "super": "SUPER", "meta": "SUPER", "mod4": "SUPER",
    }
    mods = set()
    key = None
    for value in parts:
        value = str(value).strip()
        if not value:
            return None
        mod = aliases.get(value.casefold())
        if mod:
            mods.add(mod)
        else:
            if key is not None:
                return None
            key = value.upper()
    if key is None:
        return None
    if not re.fullmatch(r"[A-Z0-9_./=+\[\];,-]{1,24}", key):
        return None
    return "+".join([*(m for m in ("SUPER", "SHIFT", "CTRL", "ALT") if m in mods), key])


def _unpack(value):
    return value.unpack() if hasattr(value, "unpack") else value


def _read_layout(tree, results: list[dict]):
    """Walk nested (id, a{sv}, av) menu trees returned by GetLayout."""
    value = _unpack(tree)
    if not isinstance(value, (tuple, list)) or len(value) != 3:
        return
    _, raw_props, children = value
    props = {str(k): _unpack(v) for k, v in raw_props.items()}
    label = str(props.get("label") or "").replace("_", "").strip()
    shortcut = _unpack(props.get("shortcut"))
    if label and isinstance(shortcut, (tuple, list)):
        for parts in shortcut[:12]:
            parts = _unpack(parts)
            value = normalize_accelerator(parts) if isinstance(parts, (tuple, list)) else None
            if value:
                results.append({
                    "shortcut": value, "action": label[:160],
                    "category": "Application menu", "kind": "dbusmenu-explicit",
                })
    for child in children[:200]:
        _read_layout(child, results)


def discover_menu_shortcuts(window_pid: int) -> list[dict]:
    """Inspect standard menu exports owned by the exact focused-window PID.

    Bounded exploration (<=32 services, <=48 paths, <=3s) and short D-Bus
    timeouts. Missing PyGObject or menu exports simply yield no records.
    """
    if type(window_pid) is not int or window_pid <= 0:
        return []
    try:
        from gi.repository import Gio, GLib
    except (ImportError, ValueError):
        return []
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        names = bus.call_sync(
            "org.freedesktop.DBus", "/org/freedesktop/DBus",
            "org.freedesktop.DBus", "ListNames", None, None,
            Gio.DBusCallFlags.NONE, 350, None).unpack()[0]
    except Exception:
        return []
    owned = []
    for name in names:
        if name.startswith(":") or len(owned) >= 32:
            continue
        try:
            owner_pid = bus.call_sync(
                "org.freedesktop.DBus", "/org/freedesktop/DBus",
                "org.freedesktop.DBus", "GetConnectionUnixProcessID",
                GLib.Variant("(s)", (name,)), None,
                Gio.DBusCallFlags.NONE, 100, None).unpack()[0]
            if owner_pid == window_pid:
                owned.append(name)
        except Exception:
            pass
    found = []
    deadline = time.monotonic() + 3.0
    for service in owned:
        queue = ["/", "/MenuBar", "/com/canonical/menu", "/org/gtk/menus"]
        seen = set()
        while queue and len(seen) < 48 and time.monotonic() < deadline:
            path = queue.pop(0)
            if path in seen:
                continue
            seen.add(path)
            try:
                response = bus.call_sync(
                    service, path, "org.freedesktop.DBus.Introspectable",
                    "Introspect", None, None, Gio.DBusCallFlags.NONE, 120, None)
                xml = ElementTree.fromstring(response.unpack()[0])
            except Exception:
                continue
            for node in xml.findall("node"):
                child = node.get("name", "")
                if child and "/" not in child:
                    queue.append(path.rstrip("/") + "/" + child)
            if not any(i.get("name") == "com.canonical.dbusmenu"
                       for i in xml.findall("interface")):
                continue
            try:
                response = bus.call_sync(
                    service, path, "com.canonical.dbusmenu", "GetLayout",
                    GLib.Variant("(iias)", (0, -1, ["label", "shortcut"])),
                    None, Gio.DBusCallFlags.NONE, 200, None)
                layout = response.unpack()[1]
                _read_layout(layout, found)
            except Exception:
                pass
    return found[:500]
