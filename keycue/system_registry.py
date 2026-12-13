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


def running_window_processes() -> list[tuple[str, int]]:
    """Inspect Hyprland class and numeric PID only; titles are never read."""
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
    found: dict[str, int] = {}
    for obj in payload:
        if not isinstance(obj, dict):
            continue
        name, pid = obj.get("class"), obj.get("pid")
        if (not isinstance(name, str) or not name.strip() or
                type(pid) is not int or pid <= 1):
            continue
        # Include each class only once, minimizing repeated native-provider I/O.
        found.setdefault(name.strip(), pid)
    return sorted(found.items())


def running_window_classes() -> list[str]:
    return [name for name, _pid in running_window_processes()]


def audit_running_windows(windows: list[tuple[str, int]], *,
                          reader=None, max_windows: int = 24) -> dict:
    """Bounded audit of *running* apps, never launches unstarted applications.

    A reported binding is source metadata, not independently verified key
    execution. Windows above the cap are recorded as untested.
    """
    if reader is None:
        from .discovery_engine import discover_focused
        reader = discover_focused
    results = []
    for window_class, pid in windows[:max_windows]:
        try:
            report = reader(window_class, pid)
            count = len(report.shortcuts)
            sources = list(report.sources)
        except (OSError, RuntimeError, ValueError, TimeoutError):
            count, sources = 0, []
        results.append({
            "class": window_class,
            "shortcut_records": count,
            "sources": sources,
            "coverage": "reported" if count else "unavailable",
        })
    return {
        "scope": "running_applications_only",
        "checked": len(results),
        "skipped_limit": max(0, len(windows) - max_windows),
        "with_reported_shortcuts": sum(row["shortcut_records"] > 0 for row in results),
        "without_shortcut_source": [row["class"] for row in results
                                    if not row["shortcut_records"]],
        "details": results,
    }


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
    parser.add_argument("--audit", action="store_true",
                        help="Check available shortcut sources for running windows only")
    parser.add_argument("--references", action="store_true",
                        help="Count unverified installed shortcut references for running windows")
    args = parser.parse_args(argv)
    if (args.audit or args.references) and not args.running:
        parser.error("--audit and --references require --running")
    apps = scan_desktop_apps()
    windows = running_window_processes() if args.running else []
    report = summary(apps, [name for name, _pid in windows] if args.running else None)
    if args.audit:
        report["running_shortcut_audit"] = audit_running_windows(windows)
    if args.references:
        from .installed_reference import installed_kde_references
        # Reference metadata is deliberately SEPARATE from the live source
        # audit and never participates in the Keycue overlay/LED planner.
        report["installed_references"] = {
            "confidence": "unverified-installed-default",
            "not_active_shortcut_coverage": True,
            "records": [
                {"class": name,
                 "reference_count": len(installed_kde_references(name, apps=apps))}
                for name, _pid in windows[:24]
            ],
        }
    if args.all:
        report["applications"] = [asdict(a) for a in apps]
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
