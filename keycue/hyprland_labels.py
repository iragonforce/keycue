"""Human-reviewed shortcut labels from a local TOML snapshot; never execute Lua.

Exact key + modifier registration is required before any label is shown.
These labels describe reviewed configuration, not an independently verified
runtime dispatcher. The `arg` field of hyprctl responses is never read.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tomllib
from types import MappingProxyType
from typing import Mapping

from .hyprland import modifier_mask
from .keymap import normalize_key
from .layers import normalize_modifiers

DEFAULT_LABELS = Path(__file__).resolve().parent / 'data' / 'tensor-hyprland.toml'


@dataclass(frozen=True)
class LabelCatalogue:
    source: str
    actions: Mapping[tuple[int, str], str]


def load_labels(path: Path) -> LabelCatalogue:
    """Read a strict, versioned description-only catalogue. Never execute bindings."""
    try:
        data = tomllib.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f'Cannot read Hyprland labels: {exc}') from exc
    if not isinstance(data, dict) or set(data) != {'version', 'source', 'bindings'}:
        raise ValueError('Labels require exactly version, source, bindings')
    if type(data['version']) is not int or data['version'] != 1:
        raise ValueError('Labels require version = 1')
    source = data['source']
    if not isinstance(source, str) or not source.strip() or '\n' in source:
        raise ValueError('Labels source must be nonempty single-line text')
    entries = data['bindings']
    if not isinstance(entries, list):
        raise ValueError('Labels bindings must be an array of tables')
    actions: dict[tuple[int, str], str] = {}
    for index, item in enumerate(entries, 1):
        if not isinstance(item, dict) or set(item) != {'modifiers', 'key', 'action'}:
            raise ValueError(f'Label {index}: expected modifiers, key, action')
        modifiers = normalize_modifiers(item['modifiers'])
        raw_key = item['key']
        if not isinstance(raw_key, str):
            raise ValueError(f'Label {index}: key must be a string')
        key = normalize_key(raw_key)
        description = item['action']
        if not isinstance(description, str) or not description.strip() or '\n' in description:
            raise ValueError(f'Label {index}: action must be single-line text')
        identity = (modifier_mask(modifiers), key)
        if identity in actions:
            raise ValueError(f'Label {index}: duplicate exact key/modifier pair')
        actions[identity] = description.strip()
    return LabelCatalogue(source.strip(), MappingProxyType(actions))
