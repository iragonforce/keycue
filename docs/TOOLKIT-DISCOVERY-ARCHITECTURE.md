# Keycue shortcut discovery: toolkit-first strategy (2026-12-13)

## Goal

The focused application's **effective** shortcuts should appear in Keycue,
without a separate maintained adapter for each of the user's 30+ apps.

## Platform limitation

There is no universal Linux API for enumerating every shortcut of every
application. Keyboard event handling can live inside GUI toolkits, individual
application runtimes, Electron or a browser page, and those mappings need not be
exported. Observing a keypress does **not** prove what action it triggered.

## General providers, in order

1. **AT-SPI2 Action**: enumerate accessible action objects scoped to the
   focused application PID; read `GetKeyBinding`/shortcut field. This covers
   apps that expose correct accessibility actions, independent of toolkit.
2. **Standard D-BusMenu**: read the explicit `shortcut` properties already
   supported by `keycue.dbus_menu` (not arbitrary action names).
3. **Declared app menus/accelerators**: later inspect exported
   `org.gtk.Menus` / registered GTK/Qt menus *only where mappings are
   actually exported*. GTK's internal `GtkShortcutController` is not a remote
   enumeration API.
4. **Cooperative runtime bridge** (optional): a single generic protocol that
   an app/plugin can expose for internal menu-less shortcuts, e.g. Chromium/
   browser page keymaps or Electron's application menu. Without cooperation,
   some internal bindings remain inaccessible. Never invent them.
5. **Native readers** such as Ghostty retained only as exceptional high-quality
   sources, not the primary expansion model.

A source is tagged `verified-runtime`, `exposed-menu`,
`installed-configuration`, or `unavailable`. Hyprland compositor binds
are a **separate Desktop section**, not a substitute for application shortcuts.

## Implementation stages

1. **Coverage probe**: run `python3 -m keycue.toolkit_probe --all`
   across up to 30 running windows; report AT-SPI availability, process mapping,
   and directly exposed binding counts without exposing window titles, browsing
   activity, document content, or keyboard input. `--details` is opt-in for
   focused-window shortcut values only.
2. **Provider implementation**: normalize AT-SPI accelerators and D-BusMenu
   records to Keycue's shared shortcut schema and feed them to
   `discover_focused`. Apply bounded depth, node/time limits, and caching.
3. **Correct source priority**: merge non-conflicting explicit records and
   represent source confidence/coverage. For conflicting shortcuts, prefer
   verifiable current runtime registration over fallback metadata.
4. **User experience**: application shortcuts plus separate, clearly labeled
   compositor shortcuts, only if the user opts to view both; do not display
   unrelated desktop bindings as application commands.
5. **Acceptance**: run one cross-application coverage matrix for GTK, Qt,
   Electron, Firefox-based browsers, terminal and other apps; report actual
   coverage and gaps. Only then decide whether a generic runtime export bridge
   is warranted.

## Safety

No app modification, code injection, executable memory reading, input
monitoring/keylogging, HID writes, profile write, firmware operation, root
service, or unrelated desktop configuration changes. Do not merge draft
Zen-specific PR #9 as a universal solution.
