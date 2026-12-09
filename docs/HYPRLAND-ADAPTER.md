# Hyprland shortcut snapshot adapter (read-only)

## Motivation

On `tensor`, Hyprland 0.57.2 reported 79 registered bindings, including 50 with the Super modifier bit. `hyprctl -j binds` provides a registration snapshot; parsing this allows Keycue to preview the physical keys currently bound for a modifier combination **without opening the keyboard**.

This is **not** live modifier-state detection, application-state detection, shortcut execution, or actual LED control. No Hyprland configuration is edited. There are no background processes.

## Commands

```bash
python3 -m keycue hyprland-preview --modifiers SUPER
python3 -m keycue hyprland-preview --modifiers SUPER+SHIFT
python3 -m keycue hyprland-preview --modifiers SUPER+ALT --format json
# Offline from saved source:
python3 -m keycue hyprland-preview --source ./binds.json --modifiers SUPER
```

Only `hyprctl -j binds` is invoked for a live snapshot. The optional `--source` flag reads a file instead and invokes no external process. The JSON output follows the existing Keycue virtual-frame schema plus diagnostic counts and a source label.

## Selection rules

- Exact modifier matching; no implicit inheritance from Super to Super+Shift.
- The observed XKB masks are Shift `1`, Ctrl `4`, Alt `8`, Super `64`. For example Super is `64`, Super+Shift is `65`, Super+Alt is `72`, and Super+Shift+Alt is `73`.
- Other modifier bits (e.g. NumLock/Mod2) cannot be safely represented by this first prototype; those entries are excluded and counted.
- Only the default submap (`submap = ""`) and universally registered binds are included. Nondefault submaps are excluded, not merged with the default submap.
- Mouse actions, unnamed keycode-only bindings, and names not represented by the K2 84-key layout are excluded and counted. Case differences normalize (e.g. `k` to `K`).
- Duplicate entries for a physical key are flagged **ambiguous**, not silently overwritten.
- Any binding supplied with a nonempty `description` uses that description; otherwise it is marked "Hyprland binding (action not described)". An optional release trigger is labeled separately.
- Colour is a Keycue **display convention** (Super white, Super+Shift blue, etc.), not a Hyprland configuration property. Unbound virtual keys are black. No physical LEDs are touched.

## Privacy and limits

Hyprland exposes executable commands via `arg` and opaque Lua dispatchers. **The adapter never reads, serializes, or prints `arg` and never displays raw dispatcher content**. This prevents accidental disclosure of command arguments in the virtual-frame JSON or captured diagnostic output.

Since the current Lua bindings mostly lack descriptions, the adapter can identify available **key combinations**, but cannot reliably name their actions from this snapshot alone. Actual actions require inspection of user-authored binding metadata/configuration and should not be inferred from truncated dispatcher strings.

Tests use synthetic JSON; the live `tensor` snapshot requires manual validation. Hardware flash persistence remains unresolved, and `keycue hyprland-preview` must never be wired to the existing 22-write HID effect protocol.

## Action description enrichment (P2.0b)

Tensor's default live preview loads human-reviewed shortcut labels from
`keycue/data/tensor-hyprland.toml`, based on
`iragonforce/ops:consolidate` `hosts/tensor/files/.config/hypr/hyprland.lua`.
Labels are keyed by normalized physical key and exact modifier mask, and are
used only when that key is present in a read-only live binding snapshot.
They are **not** a semantic verification of the live command or Lua closure.
For example, if the same key is rebound later, the catalogue may become stale.
The UI must state the catalogue's provenance and this limitation.

A real registered Hyprland `description` overrides a curated label.
Multiple bindings for one key remain marked ambiguous. Missing and unmatched
labels stay undescribed. `arg` and raw dispatcher strings remain inaccessible
to the resolver, the JSON output and the text renderer.

Commands:

```bash
python3 -m keycue hyprland-preview --modifiers SUPER
python3 -m keycue hyprland-preview --modifiers SUPER+SHIFT
python3 -m keycue hyprland-preview --modifiers SUPER --no-labels
python3 -m keycue hyprland-preview --source /tmp/binds.json --modifiers SUPER --labels keycue/data/tensor-hyprland.toml
```

No binding changes, background listeners, polling or hardware writes occur.
