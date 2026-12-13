# Cooperative shortcut export protocol (v1)

Keycue receives actual bindings from toolkit- or runtime-level exporters.
This protocol cannot discover shortcuts in an unwilling external process;
it provides one common target for integrations across Electron, Qt, GTK,
Gecko and other frameworks without adding a Keycue-specific app catalogue.

## Reader and source priority

The focused PID and Hyprland class identify the producer. On every reveal,
`discover_focused` reads the producer's latest private export before trying
native application readers (Ghostty) and D-BusMenu. App shortcuts never fall
back to Hyprland desktop commands without an explicitly requested desktop
scope. Each exported record is labeled `runtime-export` and
`application-exported`; this is publisher metadata, not user-verified
evidence of actual key execution. The publisher must provide the *effective*
registered binding for its active configuration, not a static default list.

## File path and safeguards

`$XDG_RUNTIME_DIR/keycue/exports/<PID>.json`

- `keycue/exports` must be owned by the current user, mode 0700.
- The file must be owned by the current user, mode 0600, regular,
  no symlink, maximum 128 KiB; write a temporary file then atomically rename.
- `pid` and Linux `/proc/PID/stat` field 22
  (`process_start_ticks`) must match the live process.
- `window_class` must match Hyprland's focused class
  (case-insensitive).
- Do not export window titles, browser tabs, document contents,
  URLs, shell commands or keypress/event histories.
- The producer should republish whenever effective registrations change
  or its window class changes; delete its file when it exits if practical.
- The registry is a display-only advisory source: a cooperating
  same-user process may publish incorrect data, so do not grant it
  authority to invoke actions, send input, write USB/HID, or modify apps.

## Example (schema v1)

```json
{
  "schema": 1,
  "pid": 2841,
  "process_start_ticks": 12345678,
  "window_class": "Chatgpt",
  "shortcuts": [
    {
      "shortcut": "CTRL+N",
      "action": "New chat",
      "category": "Chats"
    }
  ]
}
```

*Illustrative values only:* the shortcut and start ticks above are not
claims about the user's current ChatGPT process or configuration.

Accepted chord syntax uses Keycue's existing parser, including
`CTRL+N`, `SUPER+SHIFT+T` and at most four `>`-delimited chords.
There are at most 250 records, with bounded action/category strings.

## Exporter implementation

The publisher must run through an authorized framework integration:
an Electron app's main process (actual application menu and handler
registrations), an optional Qt/GTK toolkit plugin reading its effective
action registry, or a consenting browser extension/agent that can
query actual internal shortcuts. These framework shims should share a
small writer library and the same schema. An unrelated external process
cannot call a target Electron main-process API or inspect private GTK
shortcut controllers using standard AT-SPI APIs.

Do not inject code into running processes or alter packaged applications.
Do not fabricate a record from common defaults such as Ctrl+T or Cmd+N.
The next implementation milestone is one opt-in framework shim and
live verification against a real app with custom overrides.

## Optional Electron main-process exporter

A reusable, dependency-free CommonJS helper is available in
`integrations/electron/keycue-exporter.cjs`. It works only when **an app
developer explicitly imports it from the Electron main process**; it is not
loaded into any installed application, and it cannot enumerate shortcuts of
uncooperative third-party apps.

```js
const { app, Menu } = require("electron");
const { startElectronExporter } =
  require("/path/to/keycue/integrations/electron/keycue-exporter.cjs");

app.whenReady().then(() => {
  // Must match the application's actual Hyprland window class.
  const stop = startElectronExporter({
    electron: { Menu },
    windowClass: "YOUR_WINDOW_CLASS",
  });
  app.on("before-quit", stop);
});
```

The helper polls `Menu.getApplicationMenu()` at a bounded interval and
writes only accelerator-bearing, enabled, visible menu items with a stable
`item.id` or `item.role` by default. Private/dynamic menu labels are not
read unless the integrating app explicitly enables label use or provides a
trusted action-naming callback. Internal webview shortcuts, command palettes
and custom event handlers that are not represented in Electron's Menu remain
unavailable; an app-authorized publisher must supply those registrations.
Binding labels describe application metadata, not proof of observed execution.
Electron `registerAccelerator: false` entries are intentionally excluded.
No application's code or package is patched as part of this repository.

Node validation:
```bash
node --test integrations/electron/keycue-exporter.test.cjs
```

## Validation

```bash
python3 -m unittest discover -s tests -q
```

The reader requires no dependency beyond Python standard library and
existing Keycue modules; absence of a publisher returns no records.
