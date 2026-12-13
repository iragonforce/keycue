"""Read user-defined KDE/KXMLGUI application shortcuts, without launching apps.

This is framework-wide explicit configuration data, not an enumeration of
stock defaults or proof that a runtime action is currently active.
"""
from __future__ import annotations

import configparser
import os
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from .app_discovery import _shortcut
from .system_registry import identify_window, scan_desktop_apps, DesktopApp

MAX_FILE = 131_072
ALIAS_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,79}\Z")
ACTION_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.:-]{0,89}\Z")


def _application_aliases(desktop_id: str, apps: list[DesktopApp]) -> list[str]:
    for app in apps:
        if app.desktop_id != desktop_id:
            continue
        candidates = [app.executable, app.desktop_id[:-8].split(".")[-1]]
        return list(dict.fromkeys(x for x in candidates if ALIAS_RE.fullmatch(x)))
    return []


def _safe_action(value: str) -> str | None:
    if not ACTION_RE.fullmatch(value):
        return None
    # Never surface URL/path-like service menu IDs from user-defined shortcuts.
    if "://" in value or ".." in value:
        return None
    return value.replace("_", " ")


def _parsed_shortcuts(value: str):
    # KXMLGUI uses semicolon-delimited alternative sequences. A comma
    # followed by space separates multistroke Qt QKeySequence chords.
    for alt in value.split(";")[:6]:
        raw = alt.strip()
        if not raw or raw.casefold() in ("none", "default"):
            continue
        chord = re.sub(r",\s+(?=[A-Za-z]+\+)", ">", raw)
        normalized = _shortcut(chord)
        if normalized:
            yield normalized


def parse_kxmlgui_override(xml: bytes) -> list[dict]:
    """Only ActionProperties Action shortcut overrides, not layout actions."""
    if len(xml) > MAX_FILE or b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
        return []
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    records = []
    for properties in root.iter():
        if properties.tag.rsplit("}", 1)[-1] != "ActionProperties":
            continue
        for element in properties:
            if element.tag.rsplit("}", 1)[-1] != "Action":
                continue
            action = _safe_action(element.get("name", ""))
            if not action:
                continue
            for shortcut in _parsed_shortcuts(element.get("shortcut", "")):
                records.append({
                    "shortcut": shortcut, "action": action,
                    "category": "Configured actions", "kind": "application-configured",
                    "source": "KDE user KXMLGUI override",
                    "confidence": "configured-not-runtime-verified",
                })
    return records[:250]


def parse_kconfig_shortcuts(data: str) -> list[dict]:
    """Read only the [Shortcuts] override group, never other KConfig values."""
    parser = configparser.ConfigParser(interpolation=None, strict=False,
                                       delimiters=("=",))
    parser.optionxform = str
    try:
        parser.read_string(data)
    except configparser.Error:
        return []
    if "Shortcuts" not in parser:
        return []
    rows = []
    for action_id, setting in list(parser["Shortcuts"].items())[:250]:
        action = _safe_action(action_id)
        if not action:
            continue
        for shortcut in _parsed_shortcuts(setting):
            rows.append({
                "shortcut": shortcut, "action": action,
                "category": "Configured actions", "kind": "application-configured",
                "source": "KDE user KConfig override",
                "confidence": "configured-not-runtime-verified",
            })
    return rows[:250]


def _read_small(path: Path) -> bytes | None:
    """Bounded, regular, same-user file reads; no symlinks."""
    try:
        if path.is_symlink() or not path.is_file():
            return None
        stat = path.stat()
        if stat.st_uid != os.getuid() or stat.st_size > MAX_FILE:
            return None
        with path.open("rb") as handle:
            data = handle.read(MAX_FILE + 1)
        return data if len(data) <= MAX_FILE else None
    except OSError:
        return None


def discover_kde_shortcuts(window_class: str, *,
                           applications: list[DesktopApp] | None = None,
                           config_home: Path | None = None,
                           data_home: Path | None = None) -> list[dict]:
    """Only same-user explicit KDE shortcut overrides for an exact app identity.

    No fallback to any other user's config or stock KDE application shortcuts.
    """
    if not window_class:
        return []
    apps = applications if applications is not None else scan_desktop_apps()
    identity = identify_window(window_class, apps)
    if not identity or identity["match"] != "exact":
        return []
    aliases = _application_aliases(identity["desktop_id"], apps)
    if not aliases:
        return []
    config_home = config_home or Path(
        os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")
    )
    data_home = data_home or Path(
        os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local/share")
    )
    rows = []
    for alias in aliases:
        # KF5 and KF6 may coexist across installed applications.
        for version in ("kxmlgui6", "kxmlgui5"):
            directory = data_home / version / alias
            if not directory.is_dir() or directory.is_symlink():
                continue
            for candidate in sorted(directory.glob("*ui.rc"))[:8]:
                data = _read_small(candidate)
                if data:
                    rows.extend(parse_kxmlgui_override(data))
        source = config_home / (alias + "rc")
        data = _read_small(source)
        if data:
            try:
                rows.extend(parse_kconfig_shortcuts(data.decode("utf-8")))
            except UnicodeError:
                pass
    # Deduplicate matched source entries without hiding shortcut conflicts.
    seen = set()
    output = []
    for row in rows:
        key = (row["shortcut"], row["action"])
        if key not in seen:
            output.append(row)
            seen.add(key)
        if len(output) >= 250:
            break
    return output
