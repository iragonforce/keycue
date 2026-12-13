"""Read-only cross-application shortcut capability inventory (AT-SPI + D-BusMenu).

Diagnostic only: never invokes actions, registers key listeners, examines text
contents, modifies application profiles, or communicates with any HID device.
AT-SPI can expose a *subset* of shortcuts through its Action interface.
"""
from __future__ import annotations

import argparse
from collections import deque
from dataclasses import dataclass
import json
import subprocess
import time


@dataclass(frozen=True)
class Scan:
    nodes: int
    action_nodes: int
    shortcuts: tuple[str, ...]
    truncated: bool


def direct_shortcut(binding: str) -> str | None:
    """AT-SPI Action's format is mnemonic;menu-sequence;direct-shortcut.

    The first two parts are deliberately ignored: they are not generally
    shortcuts that work while the menu is closed.
    """
    if not isinstance(binding, str):
        return None
    fields = binding.split(";", 2)
    if len(fields) != 3:
        return None
    value = fields[2].strip()
    return value[:128] if value else None


def scan_tree(root, *, max_nodes: int = 240, max_depth: int = 8,
              max_seconds: float = 2.5) -> Scan:
    """Bounded breadth-first AT-SPI traversal using only read methods."""
    queue = deque([(root, 0)])
    scanned = 0
    action_nodes = 0
    found: set[str] = set()
    deadline = time.monotonic() + max_seconds

    while queue and scanned < max_nodes and time.monotonic() < deadline:
        node, depth = queue.popleft()
        scanned += 1
        try:
            role = str(node.get_role_name() or "").casefold()
        except Exception:
            role = ""

        # Avoid traversing website content and document text. Keycue must not
        # crawl private chats, page inputs, documents or browser content.
        if role in {"document", "document web", "web document", "article"}:
            continue

        try:
            action = node.get_action_iface()
            if action is not None:
                action_nodes += 1
                count = min(max(0, int(action.get_n_actions())), 8)
                for i in range(count):
                    candidate = direct_shortcut(action.get_key_binding(i))
                    if candidate is not None:
                        found.add(candidate)
        except Exception:
            pass

        if depth >= max_depth:
            continue
        try:
            count = min(max(0, int(node.get_child_count())), 300)
            for i in range(count):
                child = node.get_child_at_index(i)
                if child is not None:
                    queue.append((child, depth + 1))
        except Exception:
            continue

    return Scan(scanned, action_nodes, tuple(sorted(found)),
                bool(queue))


def _atspi_apps():
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
        desktop = Atspi.get_desktop(0)
        if desktop is None:
            return [], "AT-SPI desktop unavailable"
        applications = []
        for i in range(min(max(int(desktop.get_child_count()), 0), 128)):
            try:
                app = desktop.get_child_at_index(i)
                if app is None:
                    continue
                pid = int(app.get_process_id())
                toolkit = str(app.get_toolkit_name() or "unknown")[:48]
                applications.append((pid, toolkit, app))
            except Exception:
                continue
        return applications, None
    except Exception as exc:
        # A missing accessibility bus may raise GLib.Error, not RuntimeError.
        return [], "AT-SPI unavailable (" + type(exc).__name__ + ")"


def _hypr_clients():
    try:
        response = subprocess.run(
            ["hyprctl", "-j", "clients"], capture_output=True, text=True,
            check=True, timeout=3,
        )
        rows = json.loads(response.stdout)
        return sorted({
            (str(row.get("class") or "")[:80], int(row.get("pid") or 0))
            for row in rows if isinstance(row, dict)
            and row.get("class") and int(row.get("pid") or 0) > 0
        })
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def _focused():
    try:
        output = subprocess.run(
            ["hyprctl", "-j", "activewindow"], capture_output=True,
            text=True, check=True, timeout=3,
        )
        row = json.loads(output.stdout)
        return str(row.get("class") or "")[:80], int(row.get("pid") or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return "", 0


def _ppid(pid: int) -> int:
    """Read only the parent PID, never process arguments or environment."""
    if pid <= 1:
        return 0
    try:
        from pathlib import Path
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("PPid:"):
                return int(line.split(":", 1)[1].strip())
    except (OSError, ValueError):
        return 0
    return 0


def _exe_name(pid: int) -> str:
    if pid <= 0:
        return "unknown"
    try:
        from pathlib import Path
        return Path(f"/proc/{pid}/exe").resolve().name[:48]
    except OSError:
        return "unknown"


def _parents(pid: int, limit: int = 6) -> tuple[int, ...]:
    seen = {pid}
    result = []
    for _ in range(limit):
        parent = _ppid(pid)
        if parent <= 1 or parent in seen:
            break
        result.append(parent)
        seen.add(parent)
        pid = parent
    return tuple(result)


def pid_relation(window_pid: int, atspi_pid: int) -> str:
    """Diagnostic hint only, never a verified identity or binding source."""
    if window_pid <= 0 or atspi_pid <= 0:
        return "none"
    if window_pid == atspi_pid:
        return "exact"
    if atspi_pid in _parents(window_pid):
        return "AT-SPI ancestor"
    if window_pid in _parents(atspi_pid):
        return "AT-SPI descendant"
    return "none"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only cross-app shortcut coverage probe")
    parser.add_argument("--all", action="store_true",
                        help="Inspect up to 30 running application processes")
    parser.add_argument("--details", action="store_true",
                        help="Print raw shortcuts, not action/window/document contents")
    parser.add_argument("--diagnose-pids", action="store_true",
                        help="Print all accessibility process IDs and executable basenames")
    parser.add_argument("--audit-menus", action="store_true",
                        help="Count standard D-BusMenu shortcuts for inspected windows")
    args = parser.parse_args(argv)

    clients = _hypr_clients() if args.all else [_focused()]
    clients = [(name, pid) for name, pid in clients if pid > 0]
    if args.all:
        clients = clients[:30]

    applications, error = _atspi_apps()
    print("AT-SPI:", error or f"{len(applications)} accessible applications", flush=True)
    print("Hyprland windows:", len(clients), flush=True)
    if args.diagnose_pids:
        print("AT-SPI processes: PID | executable | toolkit | window PID relation", flush=True)
        for apid, toolkit, _app in applications:
            links = [f"{name}:{pid} ({pid_relation(pid, apid)})"
                     for name, pid in clients
                     if pid_relation(pid, apid) != "none"]
            print(f"{apid} | {_exe_name(apid)} | {toolkit} | "
                  f"{', '.join(links) if links else 'none'}", flush=True)
    print("class | PID | toolkit | AT-SPI direct shortcuts | visited nodes", flush=True)
    for name, pid in clients:
        matches = [(toolkit, app) for apid, toolkit, app in applications if apid == pid]
        if not matches:
            print(f"{name} | {pid} | not exposed/mismatched PID | 0 | 0", flush=True)
            continue
        toolkit, app = matches[0]
        result = scan_tree(app)
        print(f"{name} | {pid} | {toolkit} | {len(result.shortcuts)} | "
              f"{result.nodes}{' (scan limit)' if result.truncated else ''}", flush=True)
        if args.details:
            for shortcut in result.shortcuts[:30]:
                print("  shortcut: " + shortcut, flush=True)

    if args.audit_menus and clients:
        try:
            from .dbus_menu import discover_menu_shortcuts
            print("D-BusMenu explicit shortcut count by client PID:", flush=True)
            for name, pid in clients:
                try:
                    menu = discover_menu_shortcuts(pid)
                    print(f"{name} | {pid} | {len(menu)}", flush=True)
                except Exception as exc:
                    print(f"{name} | {pid} | unavailable ({type(exc).__name__})", flush=True)
        except ImportError:
            print("D-BusMenu adapter unavailable", flush=True)

    if not args.all and clients:
        # Generic menu adapter already present in Keycue. Query only focused
        # application: its existing bounds may take a few seconds per PID.
        try:
            from .dbus_menu import discover_menu_shortcuts
            menu = discover_menu_shortcuts(clients[0][1])
            print("D-BusMenu explicit shortcuts:", len(menu), flush=True)
        except (ImportError, OSError, RuntimeError, ValueError):
            print("D-BusMenu: unavailable", flush=True)
    print("Hardware writes: disabled; no input capture", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
