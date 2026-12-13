"""Focused-window shortcut discovery with verifiable provenance.

Only explicit bindings are shown. GTK actions alone are not shortcuts.
The legacy native reader is retained, and generic D-BusMenu readers can add
bindings for any application exposing the standard `shortcut` property.
No keyboard input is intercepted or executed.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .app_discovery import discover_app_shortcuts
from .runtime_export import discover_runtime_shortcuts
from .kde_config import discover_kde_shortcuts


@dataclass(frozen=True)
class DiscoveryReport:
    shortcuts: tuple[dict, ...]
    sources: tuple[str, ...]
    status: str
    note: str

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "sources": list(self.sources),
            "count": len(self.shortcuts),
            "note": self.note,
        }


def _valid(item: dict) -> bool:
    return (isinstance(item, dict)
            and isinstance(item.get("shortcut"), str)
            and bool(item["shortcut"].strip())
            and isinstance(item.get("action"), str)
            and bool(item["action"].strip()))


def combine_sources(*sources: tuple[str, list[dict]]) -> DiscoveryReport:
    """Merge only explicit shortcut records, preferring earlier sources.

    Dedupe by shortcut + action (not shortcut alone: conflicts may be real).
    """
    items = []
    used_sources = []
    seen = set()
    for source_name, records in sources:
        added = 0
        for record in records:
            if not _valid(record):
                continue
            shortcut = record["shortcut"].strip().upper()
            action = record["action"].strip()
            identity = (shortcut, action)
            if identity in seen:
                continue
            seen.add(identity)
            item = dict(record)
            item["shortcut"] = shortcut
            item["action"] = action
            item.setdefault("category", "Other")
            item["source"] = source_name
            items.append(item)
            added += 1
        if added:
            used_sources.append(source_name)
    if items:
        note = ("Application shortcuts are reported by the sources listed; "
                "absence of a shortcut does not prove it is unbound.")
        return DiscoveryReport(tuple(items), tuple(used_sources), "partial", note)
    return DiscoveryReport((), (), "unavailable",
                           "No app-specific shortcut metadata exposed; Hyprland desktop bindings are separate.")


def process_executable_name(pid: int) -> str:
    """Read only the focused process executable basename, never argv or titles.

    A launcher can set a custom Wayland app_id (e.g. Ghostty as com.btop.term)
    without changing the underlying application's shortcut registrations.
    """
    if type(pid) is not int or pid <= 1:
        return ""
    try:
        return Path(f"/proc/{pid}/exe").resolve(strict=True).name.casefold()[:96]
    except (OSError, RuntimeError, ValueError):
        return ""


def discover_focused(window_class: str, pid: int = 0, *,
                     native_reader: Callable[[str], list[dict]] = discover_app_shortcuts,
                     bus_reader: Callable[[int], list[dict]] | None = None,
                     runtime_reader: Callable[[int, str], list[dict]] | None = None,
                     kde_reader: Callable[[str], list[dict]] | None = None,
                     executable_reader: Callable[[int], str] = process_executable_name,
                     ) -> DiscoveryReport:
    """Query at reveal-time. Generic reader may return no data; never guess."""
    native = []
    try:
        native = native_reader(window_class) or []
    except (OSError, RuntimeError, ValueError, TimeoutError):
        pass
    if not native and pid > 1:
        # Exact real executable identity is more reliable than an arbitrary
        # window class; reuse all executable-keyed native providers generically.
        try:
            executable = executable_reader(pid)
            if executable and executable.casefold() != window_class.casefold():
                native = native_reader(executable) or []
        except (OSError, RuntimeError, ValueError, TimeoutError):
            pass
    generic = []
    if pid > 0:
        if bus_reader is None:
            from .dbus_menu import discover_menu_shortcuts
            bus_reader = discover_menu_shortcuts
        try:
            generic = bus_reader(pid) or []
        except (OSError, RuntimeError, ValueError, TimeoutError):
            pass
    exported = []
    if pid > 0:
        if runtime_reader is None:
            runtime_reader = discover_runtime_shortcuts
        try:
            exported = runtime_reader(pid, window_class) or []
        except (OSError, RuntimeError, ValueError, TimeoutError):
            pass
    # KDE KXMLGUI/KConfig records are explicitly configured shortcuts,
    # not proof of live runtime activation. Never substitute stock defaults.
    if kde_reader is None:
        kde_reader = discover_kde_shortcuts
    try:
        kde = kde_reader(window_class) or []
    except (OSError, RuntimeError, ValueError, TimeoutError):
        kde = []
    return combine_sources(("runtime-export", exported),
                           ("native-live", native), ("dbusmenu", generic),
                           ("kde-config", kde))
