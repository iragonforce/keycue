"""Optional reference index for shortcuts declared in installed KDE UI resources.

These are NOT live-effective bindings. They must never be fed into the
virtual lighting planner or the normal application shortcut overlay.
"""
from __future__ import annotations

import os
from pathlib import Path
import stat
import xml.etree.ElementTree as ET

from .app_discovery import _shortcut
from .system_registry import DesktopApp, identify_window, scan_desktop_apps

MAX_XML = 128_000


def _name(text: str) -> bool:
    return (bool(text) and len(text) <= 80 and
            all(c.isalnum() or c in "._-" for c in text))


def _xml_actions(xml: bytes) -> list[dict]:
    if (len(xml) > MAX_XML or b"<!DOCTYPE" in xml.upper()
            or b"<!ENTITY" in xml.upper()):
        return []
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    rows = []
    seen = set()
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1] != "Action":
            continue
        action = node.get("name", "")
        raw = node.get("shortcut", "")
        if not _name(action) or not raw:
            continue
        for alternative in raw.split(";")[:5]:
            trigger = _shortcut(alternative.strip())
            if not trigger:
                continue
            identity = trigger, action
            if identity in seen:
                continue
            seen.add(identity)
            rows.append({
                "shortcut": trigger,
                "action": action.replace("_", " "),
                "category": "Installed UI resource",
                "source": "bundled-kxmlgui-reference",
                "confidence": "unverified-installed-default",
                "kind": "reference-only",
            })
            if len(rows) >= 250:
                break
        if len(rows) >= 250:
            break
    return rows


def installed_kde_references(window_class: str, *,
                             apps: list[DesktopApp] | None = None,
                             data_dirs: list[Path] | None = None) -> list[dict]:
    """Read only packaged KXMLGUI definitions under exact application IDs.

    A returned record reflects a file shipped on disk, not that an
    application actually registered or enabled that action.
    """
    apps = apps if apps is not None else scan_desktop_apps()
    identity = identify_window(window_class, apps)
    if not identity or identity["match"] != "exact":
        return []
    app = next((a for a in apps if a.desktop_id == identity["desktop_id"]), None)
    if app is None:
        return []
    aliases = {app.executable, app.desktop_id.removesuffix(".desktop").split(".")[-1]}
    aliases = {alias for alias in aliases if _name(alias)}
    if data_dirs is None:
        value = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share")
        data_dirs = [Path(directory) for directory in value.split(":") if directory]
    rows = []
    seen = set()
    for data_dir in data_dirs[:12]:
        for name in sorted(aliases):
            for version in ("kxmlgui6", "kxmlgui5"):
                directory = data_dir / version / name
                if directory.is_symlink() or not directory.is_dir():
                    continue
                for file in sorted(directory.glob("*ui.rc"))[:12]:
                    try:
                        if file.is_symlink():
                            continue
                        info = file.stat()
                        if (not stat.S_ISREG(info.st_mode)
                                or info.st_uid not in (0, os.getuid())
                                or info.st_size > MAX_XML):
                            continue
                        content = file.read_bytes()
                        for row in _xml_actions(content):
                            unique = (row["shortcut"], row["action"])
                            if unique not in seen:
                                rows.append(row)
                                seen.add(unique)
                    except (OSError, UnicodeError):
                        continue
                    if len(rows) >= 250:
                        return rows[:250]
    return rows
