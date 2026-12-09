# Keyboard visual preview (P3.0a)

`keycue.overlay` generates a **self-contained, offline HTML** representation of the legacy 84-key Keychron K2 using Keycue's live Hyprland shortcut snapshots and curated action descriptions. It is a manual, click-to-preview prototype, **not** a native Wayland overlay or a live modifier-key listener.

Run on `tensor` (no sudo):

```bash
python3 -m keycue.overlay --output ~/keycue-preview.html
xdg-open ~/keycue-preview.html
```

Move the browser window to DP-3 (secondary monitor) yourself. It does **not** automatically relocate windows or install any Hyprland rules. Select the Super, Super+Shift, or other available modifier layer using the buttons. Click an illuminated key to see its action. Search filters the current layer's list.

The generated file is an immutable **snapshot** of one `hyprctl -j binds` invocation. It contains only keys, safe display colours, action labels, provenance, and schematic keyboard geometry. It never stores raw `arg` or `dispatcher` fields. It does not receive key events or query the system after generation, and it cannot modify the keyboard. To regenerate after changing bindings:

```bash
python3 -m keycue.overlay --output ~/keycue-preview.html --force
```

Use saved fixtures without invoking Hyprland:

```bash
python3 -m keycue.overlay --source ./binds.json --output ./fixture-preview.html
python3 -m keycue.overlay --source ./binds.json --labels keycue/data/tensor-hyprland.toml --output ./fixture-preview.html
```

**Safety and privacy:** No `/dev/hidraw*` access, no HID writes, no background process, no network requests, and no changes to Hyprland bindings. HTML content has a restrictive Content Security Policy and uses text-only DOM insertion for action labels. An existing output is not overwritten without `--force`; generated files are written with owner-only permissions. Curated actions can become stale; do not mistake a matched key for live command-semantic verification.

The keyboard geometry is an approximate schematic; physical placement has not been measured against the specific keyboard. The future native DP-3 overlay and held-modifier event provider are independent follow-on milestones. **Do not connect this UI to the legacy 22-write HID effect transaction**, because nonvolatile storage behaviour remains unresolved.
