"""Generic read-only Keycue shortcut export protocol for cooperative runtimes.

No injection, accessibility data capture, app profile parsing, keyboard hooks,
shell commands, D-Bus calls, or HID operations. Exporters run in the app's own
runtime and atomically publish the registered shortcut list on changes.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat
from typing import Any

from .app_discovery import _shortcut

MAX_BYTES = 128_000
MAX_SHORTCUTS = 250


def process_start_ticks(pid: int) -> int | None:
    """Linux /proc/PID/stat field 22; disambiguates recycled process IDs."""
    if pid <= 1:
        return None
    try:
        raw = Path(f"/proc/{pid}/stat").read_text()
        # The command name inside (...) may contain spaces and parentheses.
        remainder = raw[raw.rindex(")") + 2:].split()
        return int(remainder[19])
    except (OSError, ValueError, IndexError):
        return None


def _valid_label(value: Any, max_length: int) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value.strip()) <= max_length
        and not any(ord(char) < 32 or ord(char) == 127 for char in value)
    )


def parse_export(payload: Any, *, pid: int,
                 window_class: str, start_ticks: int) -> list[dict]:
    """Reject stale/mismatched publishers and never infer missing shortcuts."""
    if (not isinstance(payload, dict)
            or type(payload.get("schema")) is not int
            or payload["schema"] != 1):
        return []
    if type(payload.get("pid")) is not int or payload["pid"] != pid:
        return []
    if type(payload.get("process_start_ticks")) is not int:
        return []
    if payload["process_start_ticks"] != start_ticks:
        return []
    if not isinstance(payload.get("window_class"), str):
        return []
    if payload["window_class"].casefold() != window_class.casefold():
        return []
    raw = payload.get("shortcuts")
    if not isinstance(raw, list) or len(raw) > MAX_SHORTCUTS:
        return []
    records = []
    seen = set()
    for obj in raw:
        if not isinstance(obj, dict):
            continue
        chord = obj.get("shortcut")
        action = obj.get("action")
        category = obj.get("category", "Other")
        if not _valid_label(chord, 128):
            continue
        if not _valid_label(action, 120):
            continue
        if not _valid_label(category, 60):
            continue
        parsed = _shortcut(chord)
        if parsed is None:
            continue
        identity = (parsed, action)
        if identity in seen:
            continue
        seen.add(identity)
        records.append({
            "shortcut": parsed,
            "action": action.strip(),
            "category": category.strip(),
            "kind": "application-exported",
            "source": "cooperative runtime",
        })
    return records


def discover_runtime_shortcuts(pid: int, window_class: str,
                               *, runtime_dir: Path | None = None,
                               start_ticks: int | None = None) -> list[dict]:
    """Read a same-user, private and PID-bound JSON snapshot from XDG_RUNTIME_DIR.

    The publisher is optional and trusted only for display, never execution.
    The data file must be updated atomically when bindings change.
    """
    if pid <= 1 or not window_class:
        return []
    if start_ticks is None:
        start_ticks = process_start_ticks(pid)
    if start_ticks is None:
        return []
    if runtime_dir is None:
        root = os.environ.get("XDG_RUNTIME_DIR", "")
        if not root:
            return []
        runtime_dir = Path(root)
    directory = runtime_dir / "keycue" / "exports"
    directory_fd = -1
    fd = -1
    try:
        directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        dir_info = os.fstat(directory_fd)
        if not stat.S_ISDIR(dir_info.st_mode) or dir_info.st_uid != os.getuid():
            return []
        if stat.S_IMODE(dir_info.st_mode) & 0o077:
            return []
        fd = os.open(f"{pid}.json", os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory_fd)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) & 0o077
                or info.st_size > MAX_BYTES):
            return []
        with os.fdopen(fd, "rb", closefd=True) as source:
            fd = -1
            encoded = source.read(MAX_BYTES + 1)
        if len(encoded) > MAX_BYTES:
            return []
        payload = json.loads(encoded.decode("utf-8"))
    except (OSError, UnicodeError, ValueError):
        return []
    finally:
        if fd >= 0:
            os.close(fd)
        if directory_fd >= 0:
            os.close(directory_fd)
    return parse_export(payload, pid=pid, window_class=window_class,
                        start_ticks=start_ticks)
