# Implementation plan — keycue

## Objective

Make keyboard LEDs serve as a **contextual shortcut guide**. Example: holding Super in Hyprland illuminates only `V`, `T`, and `F` in white; adding Shift changes the illuminated keys. Future versions also convey the currently focused application's available actions. The keyboard remains a normal input device.

## Constraints

- Host: `tensor` (Arch Linux, Hyprland, wired Keychron K2 RGB V2).
- Preserve stock firmware and the existing OpenRGB setup for other devices.
- Avoid redundant services, invasive remapping, or changing existing shortcut bindings.
- Treat `iragonforce/ops` as the host deployment source of truth.
- All automatic repeated writes **blocked** while nonvolatile persistence is unknown.

## Milestones

| Stage | Deliverable | Acceptance | State |
|---|---|---|---|
| P1.0 | Identify K2 HID, confirm V/T/F | Only V/T/F white, all other keys off | **Physically verified** 2026-11-22 |
| P1.1 | Reproducible CLI + mapping + tests | Dry-run by default; 22 writes generated; no dependencies | **Implemented; offline tests passed** |
| P1.2 | Test packaged CLI on K2 | Exactly correct pattern; input still works; document latency | **Pending** |
| P1.3 | Nonvolatile persistence analysis | Evidence-based determination of write endurance / memory effects | **Research in progress; still unverified and blocking loops** |
| P1.4 | Low-latency safe update transport | Nonpersistent update, repeatably <50 ms end-to-end if hardware permits | **Pending research** |
| P2-prep | Hardware-free layer resolver | Manual Super / Super+Shift / app preview; JSON virtual frames | **Implemented offline; no live input** |
| P2.0a | Hyprland binding snapshot adapter | Read-only, exact-modifier virtual LED frames | **Implemented; tensor verified (42 tests)** |
| P2.0c | Live held-modifier / focused-window events | Only virtual display; no HID writes | **Pending** |
| P2.0b | Curated action labels | Source-reviewed descriptions on exact live keys; no bind changes | **Implemented; tensor verified (54 tests)** |
| P2.1 | Focused app layers | Zen Browser, FreeCAD, Ghostty, Neovim, tmux | **Pending P2.0** |
| P3.0a | Manual browser visual preview | Interactive 84-key diagram; read-only Hyprland snapshot | **Patch ready; tensor validation pending** |
| P3.0b | Native secondary-display overlay | Show key labels on DP-3 without focus interception | **Pending P3.0a** |

### Immediate next action

Generate the self-contained visual preview with `python3 -m keycue.overlay --output ~/keycue-preview.html` on `tensor`; open it on DP-3 and verify modifier-layer buttons, key labels and search. No live modifier listener or hardware lighting integration is included. Continue K2 persistence research separately.

### P1.3 evidence plan (read-only first)

1. Find the exact K2 V2 board/controller and relevant firmware/reverse engineering references.
2. Establish what `WRITE_LED_SPECIAL_EFFECT_AREA` (`0x13`) does (RAM, flash, or EEPROM). The OpenRGB `AUTOMATIC_SAVE` flag is suggestive but not conclusive.
3. Investigate the documented-but-unverified `LED_SYNC_INITIAL`/`START`/`STOP` commands from published drivers/firmware, without sending speculative commands to live hardware.
4. Only after evidence supports a safe transient protocol: add a separate transport, mock tests and an opt-in manual A/B timing benchmark. Keep the old transaction as an explicitly risky fallback.

### Phase 2 interface proposal (not implemented)

`modifier_state + active_window + application_state -> ShortcutMap -> LED key-colour frame`.
Use event changes, not polling or permanent remaps; preserve a normal base layer. Initially expose a static Hyprland map, then app-specific adapters. Use a low-priority, user-session service only if a safe, nonpersistent update path has been proven.

### Phase 3 interface proposal

P3.0a is a self-contained browser preview of an immutable Hyprland shortcut snapshot. A later native Wayland overlay will be anchored to DP-3 and consume the same virtual frames without intercepting keyboard focus.

## Operational risks and rollback

See `SAFETY.md`. No firmware flash is in scope. Since original onboard RGB state is not backed up, a true bit-for-bit lighting-state rollback is unavailable; user-selected built-in effects are the immediate visual fallback. No persistent host config is changed by v0.1.
