# System-wide application registry (first phase)

The user's Tensor desktop has **190 XDG `.desktop` entries** (2026-12-13).
These are launcher entries, **not** a count of distinct applications or
available application shortcuts: duplicates, KDE settings modules, URL
handlers, and tools coexist.

The `keycue/system_registry.py` reader enumerates all XDG application dirs
with user override precedence, skips masked launchers and reads
`StartupWMClass`, desktop IDs, names, static `Exec` executable names,
categories and visibility. It *never executes* desktop files, reads active
window titles, or copies raw `Exec` arguments. Ambiguous identities are not
silently assigned one application's shortcuts.

Run locally on tensor:

```bash
cd ~/src/keycue-toolkit-probe
python3 -m keycue.system_registry --running --audit
# Optional metadata-only summary (no provider queries):
python3 -m keycue.system_registry --running
# Optional long listing:
python3 -m keycue.system_registry --running --all
```

The optional `--running --audit` checks registered shortcut sources only for
currently open window classes (up to 24, never opens apps or reads titles),
and reports `reported` vs `unavailable`. This does not establish any
shortcuts for applications that aren't running, and source metadata does not
prove that pressing a binding will work. No hardware writes are performed.

The main CheatSheet snapshot now attaches `app.desktop_id` and
`app.identity_basis` to an unambiguous installed application when scanning
live Hyprland windows; it can display the installed app's name without
pretending that the app exposes any shortcut registrations. Offline fixture
snapshots remain independent of the local machine.

## Executable-aware native discovery (third phase)

A Hyprland window's Wayland class is not always the application's program
identity. Tensor's `com.btop.term` window runs `/usr/bin/ghostty` even
though its class is unrelated to `com.mitchellh.ghostty`. The native
discovery engine now checks the focused PID's **executable basename** via
`/proc/<pid>/exe` if its class is not recognized, and reuses the existing
native binding reader by executable. It never parses private command
arguments or window titles; a different executable (such as ChatGPT) cannot
inherit Ghostty bindings. This should expose Ghostty's actual configured
binding inventory in both window classes without an app-specific profile,
but still requires validation on the running Tensor desktop. The two
Ghostty windows may have app-instance-specific overrides that the
`ghostty +list-keybinds` CLI does not represent.

## Generic KDE user-configuration provider (second phase)

`keycue/kde_config.py` now reads explicit user-assigned shortcuts from
KXMLGUI5/KXMLGUI6 `<app>/*ui.rc` `ActionProperties` overrides and from
`[Shortcuts]` in matching local `<app>rc` KConfig files. It identifies the
focused window via the exact system registry identity first and considers
only private same-user, bounded regular files; it never reads files for
another app based on a fuzzy name match and never launches a program.

Records are labelled `source=kde-config` and
`confidence=configured-not-runtime-verified`; saved customizations can be
inactive at runtime and the provider does **not** enumerate built-in defaults.
Unknown or disabled shortcuts remain absent. It is generic to KDE
applications using those frameworks, but other frameworks and in-renderer
actions still need independently supported sources. It is not proof of
a 2/5 (or greater) live shortcut coverage until actual Tensor files are
inspected, and no K2/HID writes are permitted.

A generic live smoke check is:

```bash
python3 -m keycue.system_registry --running --audit
```

## Installed KDE shortcut references: advisory only

`keycue/installed_reference.py` now parses accelerator attributes from
package-shipped KDE KXMLGUI action descriptions across the XDG data
directories, using exact application identity and bounded read-only files.
These are **unverified installed defaults**, not known to be registered by
the application. The loader is not invoked by the normal Keycue display
or LED planner, and cannot inflate live shortcut counts.

Inspect them separately:

```bash
python3 -m keycue.system_registry --running --audit --references
```

`running_shortcut_audit` continues to report discovered shortcut records;
`installed_references` separately reports tentative installed metadata,
explicitly `not_active_shortcut_coverage=true`. The bundled resource
source may be empty because shortcuts assigned in compiled application
code cannot necessarily be recovered from XML layouts. Support for
additional toolkit metadata requires equally conservative, provenance-aware
parsers; no private app source is changed.

## Critical limits and future work

There is no universal Linux/Wayland service exporting *all application-local*
shortcuts; neither AT-SPI nor D-BusMenu returned shortcuts for the checked
Tensor applications. An installed-app registry **does not imply shortcut
coverage**. The `shortcut_coverage` field is therefore
`not_measured` in registry reports. Source priorities remain:

1. Actual effective user-configuration or application-exported runtime
   registrations, timestamped and bound to verified application identity.
2. Generic toolkit metadata or a framework-wide producer, only when it
   reflects real registered shortcuts.
3. Version-pinned vendor defaults, if explicitly labeled as **unverified**
   and visually separated from verified bindings.
4. Unknown, with no fabricated shortcut list.

Future phases should implement a system-wide *coverage audit* mapping
installed applications and focus classes to available provider capabilities,
then add high-leverage **generic** configuration and runtime sources with
tests for custom remaps and disabled bindings. Avoid application-by-application
manual catalogs, input interception, injection into proprietary apps, and
hardware HID writes. Keep Hyprland global shortcuts separate from app-local.

Important Electron finding: Hermes on Linux intentionally installs no
application menu; the `Menu.getApplicationMenu()` exporter cannot enumerate
internal Hermes UI shortcuts and should not be considered a general solution.
