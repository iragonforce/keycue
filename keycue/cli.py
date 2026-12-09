"""CLI for one-shot Keychron K2 RGB pattern tests."""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
from collections.abc import Mapping
from .device import choose_device, discover, execute
from .keymap import KEY_INDICES, normalize_key, packet_position
from .protocol import build_transaction
from .diagnostics import describe_step, render_report
from .layers import load_profile, parse_modifiers, modifiers_label
from .hyprland import load_bindings, resolve_bindings, render_text
from .hyprland_labels import DEFAULT_LABELS, load_labels

PALETTE: dict[str, tuple[int, int, int]] = {
    'white':(255,255,255), 'black':(0,0,0),
    'red':(255,0,0), 'green':(0,255,0), 'blue':(0,0,255),
    'cyan':(0,255,255), 'magenta':(255,0,255),
    'yellow':(255,255,0), 'orange':(255,128,0),
}


def parse_rgb(value: str) -> tuple[int, int, int]:
    s = value.strip().lower()
    if s in PALETTE:
        return PALETTE[s]
    if s.startswith('#') and len(s) == 7:
        try:
            return tuple(bytes.fromhex(s[1:]))  # type: ignore[return-value]
        except ValueError:
            pass
    raise ValueError(f'Invalid colour {value!r}: use #RRGGBB or {", ".join(sorted(PALETTE))}')


def _split_keys(text: str) -> list[str]:
    parts = text.split(',')
    if any(not p.strip() for p in parts):
        raise ValueError('Key list contains an empty item')
    return [normalize_key(p) for p in parts]


def build_key_colours(keys: str | None, color: str | None, paints: list[str]) -> dict[str, tuple[int,int,int]]:
    result: dict[str, tuple[int,int,int]] = {}
    def add(names: list[str], rgb: tuple[int,int,int]) -> None:
        for key in names:
            if key in result:
                raise ValueError(f'Key {key} specified more than once')
            result[key] = rgb
    if keys is not None:
        add(_split_keys(keys), parse_rgb(color or 'white'))
    elif color is not None:
        raise ValueError('--color requires --keys')
    for item in paints:
        names, sep, col = item.partition('=')
        if not sep:
            raise ValueError(f'Expected --paint KEYS=COLOUR, received {item!r}')
        add(_split_keys(names), parse_rgb(col))
    if not result:
        raise ValueError('Supply --keys V,T,F or --paint V,T,F=white')
    return result


def _add_write_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument('--apply', action='store_true', help='Write to keyboard; default is a dry run')
    parser.add_argument('--trace-timing', action='store_true',
                        help='With --apply only: time existing HID calls; no extra USB commands')
    parser.add_argument('--acknowledge-persistence-risk', action='store_true',
                        help='Required with --apply: effect updates may write firmware flash')


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='keycue', description='Direct HID manual RGB tests for legacy K2 05ac:024f')
    subs = parser.add_subparsers(dest='command', required=True)
    subs.add_parser('identify', help='List candidate USB HID interfaces; never writes')
    subs.add_parser('keys', help='List known key names and packet positions; never writes')
    subs.add_parser('analyze', help='Describe the proven transaction offline; never opens USB')
    preview = subs.add_parser('preview', help='Simulate shortcut lighting from TOML; never opens USB')
    preview.add_argument('--profile', type=Path, default=Path(__file__).resolve().parent.parent / 'profiles/demo.toml',
                         help='Shortcut layer TOML file (default: bundled demo)')
    preview.add_argument('--modifiers', default='', help='e.g. SUPER or SUPER+SHIFT; blank means none')
    preview.add_argument('--app', help='Optional manually supplied app label, e.g. ghostty')
    preview.add_argument('--format', choices=('text', 'json'), default='text',
                         help='Text legend or machine-readable virtual frame')
    hypr = subs.add_parser('hyprland-preview', help='Read registered Hyprland binds into virtual LEDs; never opens USB')
    hypr.add_argument('--modifiers', default='SUPER', help='Exact combination, e.g. SUPER or SUPER+SHIFT')
    hypr.add_argument('--source', type=Path, help='Use saved hyprctl -j binds JSON instead of running hyprctl')
    hypr.add_argument('--labels', type=Path, help='Explicit curated labels TOML file')
    hypr.add_argument('--no-labels', action='store_true', help='Disable default curated labels')
    hypr.add_argument('--format', choices=('text', 'json'), default='text')
    sc = subs.add_parser('set', help='All black except specified keys')
    sc.add_argument('--keys', help='Comma-separated names, e.g. V,T,F')
    sc.add_argument('--color', help='Named colour or #RRGGBB, default white')
    sc.add_argument('--paint', action='append', default=[], metavar='KEYS=COLOUR',
                    help='Additional coloured groups; may be repeated')
    _add_write_flags(sc)
    _add_write_flags(subs.add_parser('off', help='Black all 84 LEDs via full pattern write'))
    return parser


def _write_pattern(colours: Mapping[str, tuple[int,int,int]], apply: bool, acknowledge: bool,
                   trace_timing: bool = False) -> int:
    if acknowledge and not apply:
        raise ValueError('--acknowledge-persistence-risk requires --apply')
    if trace_timing and not apply:
        raise ValueError('--trace-timing requires --apply')
    actions = build_transaction(colours)
    print('=== KEYCUE PHASE-1 MANUAL TEST ===')
    print(f'Illuminated keys: {len(colours)} / 84; all others: black')
    for key, rgb in sorted(colours.items()):
        print(f'  {key:11s} RGB #{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}  packet position {packet_position(key)}')
    print(f'Protocol: {sum(a.operation == "write" for a in actions)} writes; '
          f'{sum(a.operation == "read" for a in actions)} reads')
    print('WARNING: Flash persistence is unknown. DO NOT automate or loop this command.')
    if not apply:
        print('DRY RUN: no device opened and no HID commands sent.')
        return 0
    if not acknowledge:
        raise ValueError('Refusing hardware write: review docs/SAFETY.md and add --acknowledge-persistence-risk')
    node = choose_device(discover())
    print(f'Device: {node}', flush=True)
    timings = [] if trace_timing else None
    if timings is None:
        writes, elapsed = execute(node, actions)
    else:
        writes, elapsed = execute(node, actions, timings=timings)
    print(f'Sent {writes} HID writes in {elapsed:.1f} ms')
    if timings is not None:
        print('=== PER-TRANSFER TIMING (NO ADDITIONAL USB COMMANDS) ===')
        for sample in timings:
            print(f'{sample.index + 1:2d}. {sample.operation:5s} '
                  f'ioctl={sample.ioctl_ms:7.2f}ms '
                  f'pace={sample.pacing_ms:6.2f}ms '
                  f'{describe_step(sample.index, actions[sample.index])}')
        print(f'Total ioctl: {sum(x.ioctl_ms for x in timings):.2f} ms; '
              f'total pacing: {sum(x.pacing_ms for x in timings):.2f} ms')
    print('Verify LEDs visually and check typing. HID success alone does not verify physical behaviour.')
    return 0


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    try:
        if args.command == 'identify':
            candidates = discover()
            if not candidates:
                print('No Keychron 05ac:024f USB input0 HID device found')
                return 1
            for c in candidates:
                print(f'{c.device}: {c.physical_path}; read={c.readable}; write={c.writable}')
            print('VID:PID is shared by models; this does not independently confirm hardware revision.')
            return 0
        if args.command == 'analyze':
            print(render_report(build_transaction({'V': (255,255,255), 'T': (255,255,255), 'F': (255,255,255)})))
            return 0
        if args.command == 'preview':
            profile = load_profile(args.profile)
            frame = profile.resolve(parse_modifiers(args.modifiers), args.app)
            if args.format == 'json':
                print(json.dumps(frame.to_dict(), indent=2))
            else:
                print('=== KEYCUE VIRTUAL SHORTCUT PREVIEW ===')
                print('DEMO/FILE-DEFINED ACTIONS ONLY. No USB access or HID commands.')
                print(f'Context: {frame.requested_scope}; modifiers: {modifiers_label(frame.modifiers)}')
                print(f'Matched layer: {frame.matched_scope or "none"}')
                print(f'Illuminated: {len(frame.keys)} / 84; all other LEDs: black (virtual)')
                for key, cue in sorted(frame.keys.items()):
                    print(f'  {key:11s} {cue.hex_colour}  {cue.action}')
            return 0
        if args.command == 'hyprland-preview':
            mods = parse_modifiers(args.modifiers)
            if args.no_labels and args.labels is not None:
                raise ValueError('--labels cannot be combined with --no-labels')
            # On live tensor, offer conservative labels from reviewed ops config.
            # Offline fixtures are not assumed to belong to tensor.
            labels_path = None if args.no_labels else (args.labels or (DEFAULT_LABELS if args.source is None else None))
            catalogue = load_labels(labels_path) if labels_path is not None else None
            result = resolve_bindings(load_bindings(args.source), mods,
                                      labels=catalogue.actions if catalogue else None,
                                      label_source=catalogue.source if catalogue else None)
            print(json.dumps(result.to_dict(), indent=2) if args.format == 'json' else render_text(result))
            return 0
        if args.command == 'keys':
            for key in sorted(KEY_INDICES):
                print(f'{key:12s} LED index {KEY_INDICES[key]:2d}  packet position {packet_position(key):3d}')
            return 0
        if args.command == 'off':
            return _write_pattern({}, args.apply, args.acknowledge_persistence_risk, args.trace_timing)
        if args.command == 'set':
            return _write_pattern(build_key_colours(args.keys, args.color, args.paint),
                                  args.apply, args.acknowledge_persistence_risk, args.trace_timing)
        raise RuntimeError(f'Unhandled command {args.command!r}')
    except (ValueError, RuntimeError, PermissionError, OSError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        if isinstance(exc, PermissionError):
            print('TIP: inspect hidraw permissions; for a one-shot test use sudo /usr/bin/python3 -m keycue ...',
                  file=sys.stderr)
        return 2
