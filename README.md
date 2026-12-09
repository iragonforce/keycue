# keycue

**Context-aware shortcut lighting for a physical keyboard.** The longer-term goal is to show the actions available under the currently held modifiers and active application by illuminating their keycaps. Initially, the supported hardware is the **legacy Keychron K2 RGB V2** connected over USB to an Arch Linux / Hyprland desktop (`tensor`).

**Status: v0.1.0, manual proof-of-concept only.** In a physical test on 2026-11-22, Linux sent 22 HID feature reports in **174.5 ms** and the user visually confirmed that **V, T and F were white and all other key LEDs were off**. The runtime in this repository has passed offline tests, but has **not yet been exercised on the user's physical keyboard**.

## Phase 1: One-shot direct-HID control

- [x] Prove the K2's USB protocol and 84-key colour mapping (`V/T/F` confirmed physically).
- [x] Implement a dependency-free, one-shot Linux CLI with tests and dry-run default.
- [ ] Confirm the packaged CLI against the physical K2; verify non-white colours and alternate keys.
- [ ] Determine whether HID effect-area writes persist to flash/EEPROM. **Block rapid and automated updates until resolved.**
- [ ] Investigate a safe, nonpersistent lighting update path and benchmark actual visible latency (target <50 ms; stretch <20 ms).

See [the roadmap](docs/PLAN.md), [safety policy](docs/SAFETY.md), and [recorded evidence](docs/EXPERIMENTS.md).

## Virtual modifier-layer preview (no USB access)

A separate, **hardware-free** prototype now resolves demo shortcut layers and prints the virtual LED frame. It **does not** detect held modifiers or focused applications, and does **not** write RGB commands:

```bash
python3 -m keycue preview --modifiers SUPER
python3 -m keycue preview --modifiers SUPER+SHIFT
python3 -m keycue preview --app ghostty --modifiers CTRL+SHIFT
python3 -m keycue preview --app zen --modifiers SUPER --format json
```

Profiles use the validated, versioned TOML schema in [`profiles/demo.toml`](profiles/demo.toml). The demo actions are **placeholders**, not claims about actual Hyprland or application bindings. A manually supplied `--app` chooses an exact app layer when present, with fallback to a global layer. See [virtual layer design](docs/VIRTUAL-LAYERS.md).

## Live Hyprland binding preview (read-only)

Keycue can read the **currently registered** Hyprland bindings and build a virtual LED frame for a manually supplied modifier combination:

```bash
python3 -m keycue hyprland-preview --modifiers SUPER
python3 -m keycue hyprland-preview --modifiers SUPER+SHIFT
python3 -m keycue hyprland-preview --modifiers SUPER+SHIFT --no-labels  # raw without labels
python3 -m keycue hyprland-preview --modifiers SUPER+SHIFT+ALT --format json
# Or use a captured snapshot without invoking hyprctl:
hyprctl -j binds > /tmp/keycue-binds.json
python3 -m keycue hyprland-preview --source /tmp/keycue-binds.json --modifiers SUPER
```

The live command executes **only** `hyprctl -j binds`; it does not monitor keyboard presses, change Hyprland bindings, access HID, or send lighting commands. Modifier matching is exact. Unsupported physical keys and mouse bindings are excluded, and duplicate shortcuts for a key are marked ambiguous. Dispatcher arguments are deliberately **never printed or stored** in the virtual frame. Because many Lua bindings supply no description, their action labels are shown as **unknown** rather than guessed. See [the Hyprland adapter notes](docs/HYPRLAND-ADAPTER.md).

## Usage on tensor

Requires Python 3.11+, Linux `hidraw`, and a **wired USB connection**. Does not require OpenRGB, QMK, hidapi, or other Python packages.

From the repository root (no installation necessary):

```bash
python3 -m unittest discover -s tests -v
python3 -m keycue identify
python3 -m keycue analyze  # offline protocol report, no USB access
python3 -m keycue keys
python3 -m keycue set --keys V,T,F --color white
python3 -m keycue set --paint 'V,T,F=#FFFFFF' --paint 'R,M,P=#0000FF'
python3 -m keycue off
```

The above `set` and `off` commands are **dry runs**: they print the planned colour map without opening the keyboard.

**One manual hardware test only, after reading the safety notes:**

```bash
sudo /usr/bin/python3 -m keycue set --keys V,T,F --color white \
  --apply --acknowledge-persistence-risk
```

With stock udev permissions (`root:root`, `0660` on the tested machine), `sudo` is needed. `sudo` is used **only** for a selected manual hardware write; no permanent udev rule is installed. Run from the repository root so `python3 -m keycue` resolves the local package.

Optionally, if you want all keys dark, use `off` with the same two explicit flags **once**, but note that this also submits a full HID effect configuration and may persist. It is **not** a safe fast-off shortcut.

### Example key names

`V`, `T`, `F`, `LSUPER`, `LSHIFT`, `ESC`, `F1`–`F12`, `SPACE`, `ENTER`, `LEFT`, `UP`, `RIGHT`, `DOWN`, `PGUP`, `PGDN`. See `python3 -m keycue keys` for all 84 logical positions. Other physical key mappings are based on the legacy K2 driver and need visual confirmation.

### Transfer diagnostics (safe offline mode)

`python3 -m keycue analyze` prints the 25-step feature-report transaction, the exact number of writes and reads, and the minimum requested pacing time. It **does not access the keyboard**.

A `--trace-timing` flag is available with an explicitly approved single `--apply` operation to show the ioctl and pacing duration of each *existing* operation. It does not change the HID command sequence or add extra transfers, but **it does not remove persistence risk** and is not a reason to repeat hardware experiments. No loops, daemon or automatic updates are enabled.

### Current limitations

- The command uses the **complete 22-write configuration transaction**, not an optimized live-update mode.
- Repeated modifier-driven updates, animations, background services, polling, and auto-start are **intentionally not implemented**.
- `bcdDevice=1.04` was observed, but does not independently establish the installed firmware version.
- Keyboard persistence, full key layout accuracy, and hardware-visible colour-change timing are **not yet verified**.
- `05ac:024f` is shared by other Keychron models; the CLI detects interface 0 but does not assert hardware revision from USB ID alone.
- It doesn't store or reconstruct the keyboard's original on-device lighting settings.

## Repository provenance

The source was informed by [WestSmit/Artemis.Plugins.KeychronK2](https://github.com/WestSmit/Artemis.Plugins.KeychronK2), particularly `KeychronLegacyLighting` and the key-to-LED mapping, and [OpenRGB's KeychronKeyboardController](https://github.com/CalcProgrammer1/OpenRGB/tree/master/Controllers/KeychronKeyboardController). Those projects demonstrate related 64-byte feature-report protocols; the transaction included here was separately physically tested on the user's K2. Protocol adaptation is licensed GPL-2.0-or-later to remain compatible with OpenRGB's code licensing. See [`LICENSE`](LICENSE).

**Host configuration authority:** `iragonforce/ops`. This repository contains application/protocol code and project documents. Any eventual systemd units, udev rules, and host deployment records belong in `ops` and must follow its `AGENTS.md` and `docs/START-HERE.md` policy.

### Curated action labels (read-only)

On live Hyprland, `hyprland-preview` now optionally enriches empty registered
`description` fields from a reviewed **tensor** configuration snapshot in
`keycue/data/tensor-hyprland.toml`. It only labels exact modifier/key matches
that exist in the live `hyprctl -j binds` result; unknown or ambiguous binds
remain explicit. Runtime `description` takes priority. The labels are *not*
verified dispatcher semantics and can become stale after config changes.

Use `--no-labels` to see only Hyprland-provided descriptions, or `--labels FILE`
for an explicitly supplied version-1 TOML catalogue. Offline `--source FILE`
does not auto-apply tensor labels; opt in with `--labels`. No Lua is executed,
no command argument is displayed, and no HID write occurs.
