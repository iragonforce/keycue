# Keycue: live discovery and lighting frames (2026-12-09)

## Discovery (read-only)

On each Super-hold, Keycue snapshots the focused window and registered
Hyprland bindings. The unified discovery engine combines:

1. Existing native *live* application readers, such as Ghostty.
2. Generic `com.canonical.dbusmenu` explicit shortcut menu properties when
   the focused app's D-Bus service exposes them.
3. Hyprland registered bindings as fallback if an application publishes none.

`org.gtk.Actions` reports actions but not their associated accelerator keys.
AT-SPI and D-Bus did not report explicit shortcuts in the user's initial
9-application test, so neither is assumed complete. The JSON snapshot's
`discovery` object reports source, count, and partial/unavailable coverage.

## Lighting plan (strictly no physical output)

The same snapshot includes `lighting.layers`. Each of the eight Super-based
modifier combinations includes `bright`, `dim`, `led_positions`, and a full
84-entry `led_rgb` map of physical LED packet positions to hex RGB colors.
A key that cannot be mapped to the verified K2 layout increments
`unmapped_count` instead of being assigned an arbitrary LED.

Physical HID output is intentionally **disabled**. The known K2 V2 USB
feature-report transaction could write persistent effect settings. Never
invoke it repeatedly on modifier changes. A future backend needs a firmware-
version-specific, independently validated RAM-only operation, a safe restore
path, and explicit opt-in before live lighting can be enabled. This patch adds
no service, udev rule, USB access, or new keyboard listener.

## Verify on tensor

```bash
python3 -m unittest discover -s tests -q
python3 -m keycue.cheatsheet snapshot | python3 -c 'import json,sys; s=json.load(sys.stdin); print(s["discovery"]); print(s["lighting"]["mode"]); print(s["lighting"]["layers"]["SUPER"]["bright_count"])'
```
