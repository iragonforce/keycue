"""Generate a self-contained, read-only Keycue keyboard preview.

This module never imports the HID transport, polls modifier state, changes
Hyprland configuration, or runs a background service. Only an explicit CLI
invocation may obtain one `hyprctl -j binds` snapshot.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from importlib.resources import files
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any

from .hyprland import load_bindings, resolve_bindings
from .hyprland_labels import DEFAULT_LABELS, LabelCatalogue, load_labels
from .keymap import KEY_INDICES
from .layers import parse_modifiers

# A *schematic* K2 84-key representation. Positions/widths are illustrative;
# this has not been measured against the user's exact physical keyboard.
ROWS: tuple[tuple[tuple[str, float], ...], ...] = (
    tuple((name, 1.0) for name in
          'ESC F1 F2 F3 F4 F5 F6 F7 F8 F9 F10 F11 F12 PRTSC HOME PGUP'.split()),
    tuple((name, {'BACKSPACE': 1.7}.get(name, 1.0)) for name in
          'GRAVE 1 2 3 4 5 6 7 8 9 0 MINUS EQUAL BACKSPACE DELETE'.split()),
    tuple((name, {'TAB': 1.5, 'BACKSLASH': 1.5}.get(name, 1.0)) for name in
          'TAB Q W E R T Y U I O P LBRACKET RBRACKET BACKSLASH'.split()),
    tuple((name, {'CAPS': 1.7, 'ENTER': 2.1}.get(name, 1.0)) for name in
          'CAPS A S D F G H J K L SEMICOLON APOSTROPHE ENTER END'.split()),
    tuple((name, {'LSHIFT': 2.2, 'RSHIFT': 2.0}.get(name, 1.0)) for name in
          'LSHIFT Z X C V B N M COMMA DOT SLASH RSHIFT UP PGDN'.split()),
    tuple((name, {'SPACE': 5.2, 'LCTRL': 1.3, 'LSUPER': 1.3, 'LALT': 1.3,
                  'RALT': 1.3, 'FN': 1.2, 'RCTRL': 1.3}.get(name, 1.0)) for name in
          'LCTRL LSUPER LALT SPACE RALT FN RCTRL LEFT DOWN RIGHT LIGHT'.split()),
)

# These are display presets, not live held-key state. Unavailable combinations
# are omitted unless it is the default SUPER preview.
PRESETS: tuple[tuple[str, str], ...] = (
    ('SUPER', 'Super'),
    ('SUPER+SHIFT', 'Super + Shift'),
    ('SUPER+ALT', 'Super + Alt'),
    ('SUPER+SHIFT+ALT', 'Super + Shift + Alt'),
    ('SUPER+CTRL', 'Super + Ctrl'),
    ('CTRL', 'Ctrl'),
    ('ALT', 'Alt'),
    ('SHIFT+ALT', 'Shift + Alt'),
    ('NONE', 'No modifier'),
)


def keyboard_layout() -> list[list[dict[str, Any]]]:
    """Validate coverage against the protocol's canonical K2 mapping."""
    keys = [key for row in ROWS for key, _ in row]
    if len(keys) != len(KEY_INDICES) or set(keys) != set(KEY_INDICES):
        missing = set(KEY_INDICES) - set(keys)
        extra = set(keys) - set(KEY_INDICES)
        raise ValueError(f'Overlay layout does not match K2 keymap: missing={missing}, extra={extra}')
    if len(keys) != len(set(keys)):
        raise ValueError('Overlay layout contains duplicate keycaps')
    return [[{'key': key, 'width': width} for key, width in row] for row in ROWS]


def snapshot_payload(bindings: list[dict[str, Any]],
                     catalogue: LabelCatalogue | None = None) -> dict[str, Any]:
    """Reduce raw Hyprland bindings to safe display metadata only.

    Never include raw `arg`, `dispatcher`, or executable commands. Curated labels
    are a snapshot and are explicitly disclosed as such in the UI.
    """
    modes: list[dict[str, Any]] = []
    for modifiers, label in PRESETS:
        result = resolve_bindings(
            bindings, parse_modifiers(modifiers),
            labels=catalogue.actions if catalogue is not None else None,
            label_source=catalogue.source if catalogue is not None else None,
        )
        # Keep every Super preset visible for comparison. Other entries are
        # shown only when the current snapshot has matching physical keys.
        if not result.frame.keys and not modifiers.startswith('SUPER'):
            continue
        modes.append({
            'id': modifiers,
            'label': label,
            'keys': result.frame.to_dict()['keys'],
            'count': len(result.frame.keys),
            'registered_matches': result.exact_modifier_matches,
            'ambiguous': list(result.ambiguous_keys),
        })
    return {
        'schema': 1,
        'generated_at': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
        'source': 'registered-hyprland-bindings',
        'label_source': catalogue.source if catalogue else None,
        'layout': keyboard_layout(),
        'modes': modes,
    }


def render_html(payload: dict[str, Any]) -> str:
    """Embed sanitized JSON into a standalone offline HTML template."""
    template = (files('keycue').joinpath('data/overlay.html')).read_text(encoding='utf-8')
    marker = '/*__KEYCUE_DATA__*/'
    if template.count(marker) != 1:
        raise ValueError('Expected exactly one overlay data placeholder')
    # JSON embedded in an HTML <script> element requires HTML-script escaping.
    # This prevents a description like '</script><script>...' escaping the data.
    serialized = json.dumps(payload, ensure_ascii=True, separators=(',', ':'))
    serialized = serialized.replace('&', r'\u0026').replace('<', r'\u003c').replace('>', r'\u003e')
    return template.replace(marker, f'const KEYCUE = {serialized};')


def write_html(output: Path, html: str, *, force: bool = False) -> Path:
    """Write atomically and privately; never overwrite existing files implicitly."""
    path = output.expanduser().absolute()
    if path.is_symlink():
        raise ValueError(f'Refusing symlink output: {path}')
    if path.exists() and not force:
        raise FileExistsError(f'Output exists: {path}. Use --force to replace it.')
    path.parent.mkdir(parents=True, exist_ok=True)
    temp: str | None = None
    try:
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', prefix='.keycue-',
                                         suffix='.html', dir=path.parent, delete=False) as f:
            temp = f.name
            os.fchmod(f.fileno(), 0o600)
            f.write(html)
        # Check again before replacing. Not a cross-process concurrency guard,
        # so user-controlled --output should target their own directory.
        if path.is_symlink() or (path.exists() and not force):
            raise FileExistsError(f'Output appeared during generation: {path}')
        os.replace(temp, path)
        temp = None
    finally:
        if temp is not None:
            Path(temp).unlink(missing_ok=True)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog='python3 -m keycue.overlay',
        description='Create a local interactive K2 shortcut preview; no HID or live modifier tracking',
    )
    parser.add_argument('--source', type=Path,
                        help='Read a saved hyprctl JSON snapshot; omit for a single live hyprctl query')
    parser.add_argument('--labels', type=Path,
                        help='Human-curated labels TOML (default: bundled labels for live tensor)')
    parser.add_argument('--no-labels', action='store_true', help='Use registered descriptions only')
    parser.add_argument('--output', type=Path, default=Path.home() / 'keycue-preview.html')
    parser.add_argument('--force', action='store_true', help='Replace a previously generated output file')
    args = parser.parse_args(argv)
    try:
        if args.no_labels and args.labels is not None:
            raise ValueError('--labels cannot be combined with --no-labels')
        # Match hyprland-preview: offline fixtures cannot inherit tensor labels.
        labels_path = None if args.no_labels else (
            args.labels or (DEFAULT_LABELS if args.source is None else None)
        )
        catalogue = load_labels(labels_path) if labels_path else None
        bindings = load_bindings(args.source)
        payload = snapshot_payload(bindings, catalogue)
        target = write_html(args.output, render_html(payload), force=args.force)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 2
    print(f'Generated read-only Keycue preview: {target}')
    print(f'Layers: {len(payload["modes"])}; USB/HID writes: 0; background services: 0')
    print(f'Open in your browser: xdg-open {str(target)!r}')
    print('Move the browser window to DP-3 manually. No automatic monitor placement.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
