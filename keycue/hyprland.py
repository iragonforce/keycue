"""Read registered Hyprland bindings into virtual key frames, never HID writes.

This adapter is a *snapshot*: it does not monitor held keys or windows and
never executes shortcut dispatchers. The Hyprland command argument field is
intentionally ignored, including in diagnostic output.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
from types import MappingProxyType
from typing import Any, Mapping

from .keymap import normalize_key
from .layers import Cue, Frame, modifiers_label

# XKB/X11 modifier mask bits used in Hyprland 0.57.2 JSON bindings.
# Shift=1, Ctrl=4, Alt/Mod1=8, Super/Mod4=64.
MODIFIER_BITS = {'SHIFT': 1, 'CTRL': 4, 'ALT': 8, 'SUPER': 64}
SUPPORTED_MASK = sum(MODIFIER_BITS.values())

# Display-only colours; these are not derived from Hyprland configuration.
COLOURS = {
    frozenset({'SUPER'}): (255, 255, 255),
    frozenset({'SUPER', 'SHIFT'}): (0, 136, 255),
    frozenset({'SUPER', 'ALT'}): (0, 220, 220),
    frozenset({'SUPER', 'CTRL'}): (255, 170, 0),
}
DEFAULT_COLOUR = (180, 180, 180)
UNDESCRIBED = 'Hyprland binding (action not described)'


def modifier_mask(modifiers: frozenset[str]) -> int:
    if not isinstance(modifiers, frozenset) or not modifiers.issubset(MODIFIER_BITS):
        raise ValueError('Expected canonical modifiers: SUPER, SHIFT, CTRL, ALT')
    return sum(MODIFIER_BITS[m] for m in modifiers)


def load_bindings(path: Path | None = None) -> list[dict[str, Any]]:
    """Read a JSON fixture, or query one live snapshot via `hyprctl -j binds`."""
    if path is not None:
        try:
            payload = path.read_text(encoding='utf-8')
        except (OSError, UnicodeError) as exc:
            raise ValueError(f'Cannot read Hyprland binding snapshot: {exc}') from exc
    else:
        try:
            result = subprocess.run(
                ['hyprctl', '-j', 'binds'], capture_output=True,
                text=True, check=True, timeout=8,
            )
        except FileNotFoundError as exc:
            raise RuntimeError('hyprctl is not installed; use --source FILE for offline testing') from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError('hyprctl binding query timed out') from exc
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(f'hyprctl binding query failed (exit {exc.returncode})') from exc
        payload = result.stdout
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValueError(f'Invalid Hyprland binding JSON: {exc.msg}') from exc
    if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
        raise ValueError('Expected JSON array of Hyprland binding objects')
    return data


@dataclass(frozen=True)
class HyprlandPreview:
    frame: Frame
    total: int
    exact_modifier_matches: int
    skipped: dict[str, int]
    ambiguous_keys: tuple[str, ...]
    label_source: str | None = None
    label_hits: int = 0

    def to_dict(self) -> dict:
        data = self.frame.to_dict()
        data.update({
            'mode': 'hyprland-virtual-preview',
            'source': 'registered-hyprland-bindings',
            'modifier_mask': modifier_mask(self.frame.modifiers),
            'bindings_total': self.total,
            'bindings_with_exact_modifiers': self.exact_modifier_matches,
            'skipped': dict(sorted(self.skipped.items())),
            'ambiguous_keys': list(self.ambiguous_keys),
            'label_source': self.label_source,
            'labels_used': self.label_hits,
            'warning': 'Display-only snapshot; no USB access or modifier tracking',
        })
        return data


def resolve_bindings(bindings: list[dict[str, Any]], modifiers: frozenset[str],
                     *, submap: str = '',
                     labels: Mapping[tuple[int, str], str] | None = None,
                     label_source: str | None = None) -> HyprlandPreview:
    """Resolve exact modifiers in one submap; never read/print `arg`."""
    if not isinstance(submap, str):
        raise ValueError('submap must be a string')
    wanted = modifier_mask(modifiers)
    colour = COLOURS.get(modifiers, DEFAULT_COLOUR)
    actions: dict[str, list[str]] = defaultdict(list)
    skipped: Counter[str] = Counter()
    exact = 0
    label_hits = 0

    for item in bindings:
        if not isinstance(item, dict):
            raise ValueError('Expected Hyprland binding objects')
        mask = item.get('modmask')
        if type(mask) is not int or mask < 0 or mask & ~SUPPORTED_MASK:
            skipped['unsupported_modifier_mask'] += 1
            continue
        if mask != wanted:
            continue
        exact += 1
        if item.get('submap', '') != submap and item.get('submap_universal') is not True:
            skipped['other_submap'] += 1
            continue
        raw_key = item.get('key', '')
        if item.get('mouse') is True or (isinstance(raw_key, str) and raw_key.lower().startswith('mouse:')):
            skipped['mouse_binding'] += 1
            continue
        if not isinstance(raw_key, str) or not raw_key.strip():
            skipped['missing_key_name'] += 1
            continue
        try:
            key = normalize_key(raw_key)
        except ValueError:
            skipped['key_not_on_k2'] += 1
            continue
        description = item.get('description')
        if isinstance(description, str) and description.strip():
            action = description.strip()  # Registered description is authoritative.
        else:
            action = labels.get((mask, key), UNDESCRIBED) if labels is not None else UNDESCRIBED
            if action != UNDESCRIBED:
                label_hits += 1
        if item.get('release') is True:
            action += ' [on release]'
        actions[key].append(action)

    cues = {}
    ambiguous = []
    for key in sorted(actions):
        labels = actions[key]
        if len(labels) > 1:
            ambiguous.append(key)
            # Do not pretend multiple physical-key bindings are one action.
            label = f'{len(labels)} registered bindings (ambiguous)'
        else:
            label = labels[0]
        cues[key] = Cue(colour, label)

    frame = Frame(modifiers, 'global', 'hyprland' if cues else None,
                  MappingProxyType(cues))
    return HyprlandPreview(frame, len(bindings), exact, dict(skipped), tuple(ambiguous),
                           label_source, label_hits)


def render_text(preview: HyprlandPreview) -> str:
    frame = preview.frame
    lines = [
        '=== KEYCUE HYPRLAND SHORTCUT PREVIEW ===',
        'Read-only snapshot. No USB access, HID writes, or binding changes.',
        f'Modifiers: {modifiers_label(frame.modifiers)} (mask {modifier_mask(frame.modifiers)})',
        f'Hyprland registered bindings: {preview.total}; exact modifier matches: {preview.exact_modifier_matches}',
        f'Virtual illuminated keys: {len(frame.keys)} / 84',
    ]
    for key, cue in sorted(frame.keys.items()):
        lines.append(f'  {key:11s} {cue.hex_colour}  {cue.action}')
    if preview.ambiguous_keys:
        lines.append('Ambiguous keys: ' + ', '.join(preview.ambiguous_keys))
    if preview.skipped:
        lines.append('Excluded: ' + ', '.join(f'{k}={v}' for k, v in sorted(preview.skipped.items())))
    if preview.label_source:
        lines.append(f'Curated labels: {preview.label_hits} matched; source: {preview.label_source}')
        lines.append('Labels reflect a config snapshot, NOT verified live dispatcher actions.')
    else:
        lines.append('Action labels are unavailable where Hyprland descriptions are empty.')
    return '\n'.join(lines)
