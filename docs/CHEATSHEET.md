# Keycue P3.0b — hold-Super CheatSheet proof (opt-in)

**Status:** implementation and offline tests only; live Hyprland/Quickshell behavior is not verified on `tensor` yet. No autostart, keyboard permissions, binding modifications, or HID writes.

## Interaction

- Hold the effective Super key for 500 ms to show a categorized, app-aware reference on DP-5.
- Release Super to dismiss. Another key press while Super is down cancels the pending reveal so common shortcuts don't bring up the panel.
- Focused app is identified from `hyprctl -j activewindow` by its `class` only; window titles, command arguments and keystrokes are not retained.
- The reference shows *all registered desktop combinations*, not just Super, with their labels from `tensor-hyprland.toml` and the runtime description fields. The application catalogue is deliberately empty pending verified user config: no fabricated app shortcuts.
- Native Quickshell overlay uses layer-shell, with keyboard focus disabled; no input dispatch, no click-to-run features.

## Safe initial preview on tensor (does not install hook)

From the Keycue repo root:

```bash
python3 -m unittest discover -s tests -q
python3 -m keycue.cheatsheet snapshot | python3 -m json.tool | head -80
# Second command: creates a separate, foreground Quickshell instance for visual inspection.
KEYCUE_DEMO=1 PYTHONPATH="$PWD" qs -p "$PWD/keycue/qml/shell.qml"
```

Leave the `qs` process with Ctrl-C. This preview is visible only when DP-5 is available. It does not detect held keys in demo mode.

## Super hold/release hook (next controlled integration)

The source file `keycue/lua/keycue-events.lua` can be loaded *once* from the authoritative ops-managed `hyprland.lua` after review:

```lua
dofile(os.getenv("HOME") .. "/src/keycue/keycue/lua/keycue-events.lua")
```

Then start (not autostart) a normal preview with:

```bash
PYTHONPATH="$PWD" qs -p "$PWD/keycue/qml/shell.qml"
```

**Do not hot-edit the live Hyprland Lua configuration as part of the patch deployment.** Track any eventual hook change in `iragonforce/ops`, with a backup and a rollback procedure. Confirm `hl.is_key_down("Super_L")` works with the configured `altwin:swap_alt_win` keyboard mapping. The callback only emits `keycue:down`, `keycue:up`, or `keycue:cancel` using `hl.dsp.event` to socket2 and does not consume or intercept binds. There is no raw evdev access. On compositor reload the hook will be re-created as part of Lua configuration.

## Catalogue editing

`profiles/app-shortcuts.toml` is a strict, versioned TOML file. It has recognized entries for Ghostty, Zen and FreeCAD but intentionally **no shortcut entries**. Add only actions verified from the user's actual application config or reliable application documentation. Each action requires `modifiers`, `key`, `action`, `category`, and `source`.

JSON snapshot command accepts `--bindings` and `--window` fixture files to run without `hyprctl`. It never transmits `arg` or raw dispatchers, app window titles, or actual key press information. There is no USB or RGB code path here.

## Known issues and follow-up

- `qs`/Wayland runtime rendering cannot be tested in an isolated development environment; QML rendering and DPI must be verified on tensor.
- The Lua state callback relies on Hyprland 0.57 event ordering; test one short hold and one modifier shortcut before any autostart integration.
- On configuration reload while Super is held the module may lose held state; release Super to reset.
- A persistent panel on the secondary display may block pointer interactions while shown; the panel does not grab keyboard focus.
- The process is a manually started experiment, not a production service. Normal keyboard bindings and RGB remain unchanged.
