"""Read-only categorized CheatSheet snapshot for a focused Hyprland application.

Does not access keyboards, execute bindings, inspect raw dispatcher arguments,
or monitor input. All application entries are explicitly curated metadata.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

from .hyprland import MODIFIER_BITS, load_bindings, resolve_bindings
from .hyprland_labels import DEFAULT_LABELS, load_labels
from .keymap import KEY_INDICES
from .overlay import keyboard_layout
from .layers import MODIFIER_ORDER, normalize_modifiers
from .discovery_engine import discover_focused
from .lighting_plan import matching_layers, plan_lighting_layers
from .system_registry import scan_desktop_apps, identify_window

DEFAULT_CATALOGUE = Path(__file__).resolve().parent.parent / 'profiles' / 'app-shortcuts.toml'
MAX_ITEMS = 500


def category_for_action(action: str) -> str:
    label = action.casefold()
    if 'workspace' in label or 'monitor' in label:
        return 'Workspaces & displays'
    if any(word in label for word in ('window', 'fullscreen', 'maximize', 'floating', 'resize')):
        return 'Windows & layout'
    if any(word in label for word in ('clipboard', 'copy', 'paste', 'cut', 'undo', 'redo', 'select all')):
        return 'Editing & clipboard'
    if any(word in label for word in ('cursor', 'text', 'line', 'word')):
        return 'Text navigation'
    if any(word in label for word in ('screenshot', 'capture')):
        return 'Screenshots'
    if any(word in label for word in ('launch', 'terminal', 'file manager', 'open application')):
        return 'Applications'
    return 'Other desktop shortcuts'


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f'Cannot load JSON snapshot {path}: {exc}') from exc


def active_window(path: Path | None = None) -> str:
    """Only return the class; do not collect title or process arguments."""
    if path is not None:
        data = _read_json(path)
    else:
        try:
            result = subprocess.run(['hyprctl', '-j', 'activewindow'], check=True,
                                    capture_output=True, text=True, timeout=8)
        except (subprocess.SubprocessError, OSError) as exc:
            raise RuntimeError(f'Unable to read active window: {type(exc).__name__}') from exc
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise ValueError('Invalid activewindow response') from exc
    if not isinstance(data, dict):
        raise ValueError('activewindow must be a JSON object')
    name = data.get('class', '')
    return name.strip()[:128] if isinstance(name, str) else ''


def load_catalogue(path: Path) -> list[dict]:
    """Versioned local catalogue; never evaluates application config or code."""
    try:
        data = tomllib.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f'Cannot load application catalogue: {exc}') from exc
    if not isinstance(data, dict) or set(data) != {'version', 'apps'} or data['version'] != 1:
        raise ValueError('Application catalogue requires version = 1 and apps only')
    apps = data['apps']
    if not isinstance(apps, list) or len(apps) > 50:
        raise ValueError('apps must be an array of at most 50 tables')
    seen = set()
    output = []
    for index, app in enumerate(apps):
        if not isinstance(app, dict) or set(app) != {'classes', 'name', 'shortcuts'}:
            raise ValueError(f'app {index}: expected classes, name, shortcuts')
        classes = app['classes']
        name = app['name']
        items = app['shortcuts']
        if (not isinstance(classes, list) or not classes or
            any(not isinstance(c, str) or not c.strip() or len(c) > 128 for c in classes)):
            raise ValueError(f'app {index}: invalid class identifiers')
        if not isinstance(name, str) or not name.strip() or len(name) > 80:
            raise ValueError(f'app {index}: invalid name')
        if not isinstance(items, list) or len(items) > MAX_ITEMS:
            raise ValueError(f'app {index}: invalid shortcuts array')
        normalized = [c.strip().casefold() for c in classes]
        if len(normalized) != len(set(normalized)) or seen.intersection(normalized):
            raise ValueError(f'app {index}: duplicate application class')
        seen.update(normalized)
        shortcuts = []
        for item in items:
            if not isinstance(item, dict) or set(item) != {'modifiers', 'key', 'action', 'category', 'source'}:
                raise ValueError('shortcut requires modifiers, key, action, category, source')
            mods = normalize_modifiers(item['modifiers'])
            key = item['key']
            if not isinstance(key, str) or not key.strip() or len(key) > 35:
                raise ValueError('Invalid application shortcut key')
            # Application shortcuts can include keys not present on the K2; do not
            # pass these through the K2 hardware keymap or modify HID code.
            if not re.fullmatch(r'[A-Za-z0-9_+./-]+', key.strip()):
                raise ValueError('Invalid application shortcut key characters')
            for field in ('action', 'category', 'source'):
                val = item[field]
                if not isinstance(val, str) or not val.strip() or len(val) > 160 or '\n' in val:
                    raise ValueError(f'Invalid application shortcut {field}')
            shortcut = '+'.join([*(m for m in MODIFIER_ORDER if m in mods), key.strip().upper()])
            shortcuts.append({'shortcut': shortcut, 'action': item['action'].strip(),
                              'category': item['category'].strip(), 'source': item['source'].strip(),
                              'kind': 'application-curated'})
        output.append({'classes': normalized, 'name': name.strip(), 'shortcuts': shortcuts})
    return output


def build_snapshot(bindings: list[dict], window_class: str,
                   catalogue: list[dict], label_actions: dict | Any,
                   *, label_source: str = '',
                   live_app_shortcuts: list[dict] | None = None,
                   requested_scope: str = "auto") -> dict:
    """Create bounded, categorized data; live registration gates every desktop item."""
    if not isinstance(bindings, list) or not isinstance(window_class, str):
        raise ValueError('Invalid Hyprland snapshot input')
    if requested_scope not in ("auto", "application", "desktop"):
        raise ValueError("Invalid requested shortcut scope")
    app = next((a for a in catalogue if window_class.casefold() in a['classes']), None)
    groups: dict[str, list] = {}
    if app:
        for item in app['shortcuts']:
            groups.setdefault('App · ' + item['category'], []).append(item)
    for item in live_app_shortcuts or []:
        groups.setdefault('App · ' + item['category'], []).append(item)
    # Desktop-global bindings are a separate scope, never attributed to apps.
    # "auto" is retained for backwards-compatible diagnostics, but the
    # user-facing CLI defaults to application scope even when discovery fails.
    show_desktop = requested_scope == "desktop" or (
        requested_scope == "auto" and not bool(groups)
    )
    if show_desktop:
        groups.clear()
    # Enumerate all modifier combinations, including bare-function-key bindings.
    modifiers = tuple(MODIFIER_BITS)
    found = set()
    k2_layers = {}
    for mask in range(1 << len(modifiers)):
        mods = frozenset(modifiers[i] for i in range(len(modifiers)) if mask & (1 << i))
        result = resolve_bindings(bindings, mods, labels=label_actions,
                                  label_source=label_source)
        layer_id = '+'.join(
            m for m in MODIFIER_ORDER if m in mods
        ) or 'NONE'
        # Legacy desktop RGB frames must not leak into application-only
        # snapshots; the unified lighting planner uses the app groups below.
        if requested_scope != "application":
            k2_layers[layer_id] = {
                key: {'action': cue.action, 'color': cue.hex_colour}
                for key, cue in result.frame.keys.items()
            }
        for key, cue in result.frame.keys.items():
            if not show_desktop:
                continue
            label = '+'.join([*(m for m in MODIFIER_ORDER if m in mods), key])
            if label in found:
                continue
            found.add(label)
            section = 'Desktop · ' + category_for_action(cue.action)
            groups.setdefault(section, []).append({
                'shortcut': label, 'action': cue.action,
                'kind': 'registered-hyprland', 'source': label_source or 'Hyprland description',
            })
    ordered = sorted(groups.items(), key=lambda kv: (not kv[0].startswith('App ·'), kv[0]))
    return {
        'schema': 1,
        'mode': 'read-only-cheatsheet',
        'app': {'class': window_class, 'name': app['name'] if app else (window_class or 'Desktop')},
        'app_shortcuts_catalogued': bool((app and app['shortcuts']) or live_app_shortcuts),
        'display_scope': 'desktop' if show_desktop else 'application',
        'groups': [{'title': title, 'items': sorted(items, key=lambda x: x['shortcut'])}
                   for title, items in ordered],
        'keyboard': keyboard_layout(),
        'k2_layers': k2_layers,
        'notice': (
            'Showing registered Hyprland desktop shortcuts only, not application shortcuts.'
            if show_desktop else
            'No verified application shortcuts exposed for this window. '
            'Desktop bindings are available with --scope desktop.'
            if not groups else
            'Showing discovered application shortcuts; coverage may be incomplete.'
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='python3 -m keycue.cheatsheet')
    parser.add_argument('operation', choices=['snapshot'])
    parser.add_argument('--bindings', type=Path, help='Read saved hyprctl -j binds JSON')
    parser.add_argument('--window', type=Path, help='Read saved activewindow JSON')
    parser.add_argument('--catalogue', type=Path, default=DEFAULT_CATALOGUE)
    parser.add_argument('--labels', type=Path, default=DEFAULT_LABELS)
    parser.add_argument('--scope', choices=['application', 'desktop', 'auto'],
                        default='application',
                        help='Application shortcuts only by default; desktop and auto are explicit')
    args = parser.parse_args(argv)
    try:
        binds = load_bindings(args.bindings)
        app_class = active_window(args.window)
        catalogue = load_catalogue(args.catalogue)
        labels = load_labels(args.labels)
        # Query on every reveal, never cache a guessed application profile.
        app_pid = 0
        if args.window is None:
            try:
                active_info = subprocess.run(["hyprctl", "-j", "activewindow"],
                    capture_output=True, text=True, check=True, timeout=2)
                app_pid = int(json.loads(active_info.stdout).get("pid") or 0)
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
        discovery = discover_focused(app_class, app_pid)
        snapshot = build_snapshot(binds, app_class, catalogue, labels.actions,
                                  label_source=labels.source,
                                  live_app_shortcuts=discovery.shortcuts,
                                  requested_scope=args.scope)
        snapshot["discovery"] = discovery.to_dict()
        # The XDG registry identifies arbitrary installed apps, but never
        # invents shortcut bindings or overrides an ambiguous class.
        # Offline fixtures remain independent of the host's installed apps.
        if args.window is None and app_class:
            identity = identify_window(app_class, scan_desktop_apps())
            if identity is not None and identity["match"] == "exact":
                snapshot["app"]["desktop_id"] = identity["desktop_id"]
                snapshot["app"]["identity_basis"] = identity["basis"]
                if not any(app_class.casefold() in app["classes"] for app in catalogue):
                    snapshot["app"]["name"] = identity["name"]
        if args.scope == "application" and discovery.shortcuts:
            snapshot["notice"] = ("Discovered " + str(len(discovery.shortcuts)) +
                " app shortcuts from " + ", ".join(discovery.sources) +
                (". KDE saved customizations are not runtime-verified."
                 if "kde-config" in discovery.sources else
                 ". Coverage may be incomplete."))
        elif args.scope == "application" and not snapshot["groups"]:
            snapshot["notice"] = ("No verified application shortcut source available. "
                "Hyprland desktop shortcuts are intentionally hidden.")
        elif snapshot.get("display_scope") == "desktop":
            snapshot["notice"] = ("Desktop-global Hyprland shortcuts only; "
                                  "not attributed to the focused application.")
        snapshot["lighting"] = plan_lighting_layers(
            snapshot["groups"], snapshot.get("display_scope", "desktop"))
        for group in snapshot["groups"]:
            for item in group["items"]:
                layers = matching_layers(
                    item["shortcut"], snapshot["display_scope"]
                )
                item["active_layers"] = list(layers)
                item["active_layers_key"] = "|" + "|".join(layers) + "|"
        print(json.dumps(snapshot, ensure_ascii=False, separators=(',', ':')))
        return 0
    except (OSError, RuntimeError, ValueError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
