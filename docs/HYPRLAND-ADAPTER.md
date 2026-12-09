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
