"""System-wide XDG application registry for Keycue (metadata, not shortcuts).

Enumerates desktop launchers without starting applications or reading private
window titles. Exact identity matches are preferred; ambiguous IDs never
silently inherit another application's shortcuts.
"""
from __future__ import annotations

import argparse
import configparser
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import shlex
import subprocess


@dataclass(frozen=True)
class DesktopApp:
    desktop_id: str
    name: str
    startup_wm_class: str
    executable: str
    category: str
    visible: bool


def xdg_application_dirs(*, home: Path | None = None,
                         data_home: str | None = None,
                         data_dirs: str | None = None) -> list[Path]:
    home = home or Path.home()
    data_home = data_home if data_home is not None else os.environ.get("XDG_DATA_HOME", "")
    data_dirs = data_dirs if data_dirs is not None else os.environ.get(
        "XDG_DATA_DIRS", "/usr/local/share:/usr/share"
    )
    user_dir = Path(data_home) if data_home else home / ".local/share"
    return [user_dir / "applications"] + [
        Path(parent) / "applications" for parent in data_dirs.split(":") if parent
    ]


def _exec_name(command: str) -> str:
    """Only inspect an Exec command's first executable token; never execute it."""
    try:
        args = shlex.split(command, posix=True)
    except ValueError:
        return ""
    if not args:
        return ""
    if Path(args[0]).name == "env":
        args = args[1:]
        # Handle simple variable settings. Refuse complex env invocations.
        while args and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", args[0]):
            args = args[1:]
    if not args:
        return ""
    exe = Path(args[0]).name
    if exe.startswith("%") or exe in {"sh", "bash", "zsh", "python", "python3", "env"}:
        return ""
    return exe.casefold()


def _category(entry: configparser.SectionProxy, desktop_id: str) -> str:
    tags = {x.casefold() for x in entry.get("Categories", "").split(";") if x}
    if "settings" in tags:
        return "settings"
    if "game" in tags:
        return "game"
    if "network" in tags or "webbrowser" in tags:
        return "internet"
    if "development" in tags:
        return "development"
    if "office" in tags:
        return "office"
    if "audio" in tags or "video" in tags or "audiovideo" in tags:
        return "media"
    if "system" in tags:
        return "system"
    if "filemanager" in tags:
        return "files"
    if "utility" in tags:
        return "utility"
    if desktop_id.endswith("-url-handler.desktop") or desktop_id.endswith("-geo-handler.desktop"):
        return "handler"
    return "other"


def scan_desktop_apps(directories: list[Path] | None = None) -> list[DesktopApp]:
    """XDG precedence: first encountered desktop ID wins (even Hidden=true)."""
    directories = directories if directories is not None else xdg_application_dirs()
    apps: dict[str, DesktopApp] = {}
    seen = set()
    for directory in directories:
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.desktop")):
            if not path.is_file() or path.is_symlink() or path.name in seen:
                continue
            seen.add(path.name)
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            parser.optionxform = str
            try:
                with path.open(encoding="utf-8") as source:
                    parser.read_file(source)
                if not parser.has_section("Desktop Entry"):
                    continue
                entry = parser["Desktop Entry"]
                if entry.get("Type") != "Application":
                    continue
                # A user XDG override with Hidden=true masks a system launcher.
                if entry.getboolean("Hidden", fallback=False):
                    continue
                name = entry.get("Name", path.stem).strip()[:100]
                if not name:
                    continue
                wm = entry.get("StartupWMClass", "").strip()[:128]
                visible = not entry.getboolean("NoDisplay", fallback=False)
                apps[path.name] = DesktopApp(
                    desktop_id=path.name,
                    name=name,
                    startup_wm_class=wm,
                    executable=_exec_name(entry.get("Exec", "")),
                    category=_category(entry, path.name),
                    visible=visible,
                )
            except (OSError, UnicodeError, configparser.Error, ValueError):
                continue
    return list(apps.values())


def identify_window(window_class: str, apps: list[DesktopApp]) -> dict | None:
    """Resolve only an unambiguous exact identity, never similar-looking names.

    Match priority: StartupWMClass, desktop ID stem, executable basename.
    Lower-priority matches cannot override a higher-priority collision.
    """
    key = window_class.strip().casefold()
    if not key:
        return None
    candidates = (
        ("startup_wm_class", [a for a in apps if a.startup_wm_class.casefold() == key]),
        ("desktop_id", [a for a in apps if a.desktop_id[:-8].casefold() == key]),
        ("executable", [a for a in apps if a.executable and a.executable == key]),
    )
    for basis, matches in candidates:
        if not matches:
            continue
        if len(matches) != 1:
            return {"class": window_class, "match": "ambiguous",
                    "basis": basis, "candidates": len(matches)}
        app = matches[0]
        return {"class": window_class, "match": "exact", "basis": basis,
                "desktop_id": app.desktop_id, "name": app.name,
                "category": app.category}
    return None


def running_window_classes() -> list[str]:
    try:
        result = subprocess.run(
            ["hyprctl", "-j", "clients"], check=True, capture_output=True,
            text=True, timeout=3,
        )
        payload = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    if not isinstance(payload, list):
        return []
    return sorted({obj.get("class").strip() for obj in payload
                   if isinstance(obj, dict) and isinstance(obj.get("class"), str)
                   and obj.get("class").strip()})


def summary(apps: list[DesktopApp], classes: list[str] | None = None) -> dict:
    result = {
        "desktop_entries": len(apps),
        "visible_launchers": sum(a.visible for a in apps),
        "hidden_from_menus": sum(not a.visible for a in apps),
        "categories": {
            key: sum(a.category == key for a in apps)
            for key in sorted({a.category for a in apps})
        },
        "shortcut_coverage": "not_measured",
    }
    if classes is not None:
        identities = [identify_window(w, apps) for w in classes]
        result["running"] = {
            "window_classes": len(classes),
            "matched": sum(x is not None and x["match"] == "exact" for x in identities),
            "ambiguous": sum(x is not None and x["match"] == "ambiguous" for x in identities),
            "unmatched": [w for w, x in zip(classes, identities) if x is None],
            "identities": [x for x in identities if x is not None],
        }
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m keycue.system_registry")
    parser.add_argument("--running", action="store_true",
                        help="Match existing Hyprland windows, without reading titles")
    parser.add_argument("--all", action="store_true", help="Include all launcher metadata")
    args = parser.parse_args(argv)
    apps = scan_desktop_apps()
    report = summary(apps, running_window_classes() if args.running else None)
    if args.all:
        report["applications"] = [asdict(a) for a in apps]
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
