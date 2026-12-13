"""Context switching contract for the read-only Keycue cheat sheet."""
import unittest
from pathlib import Path

from keycue.cheatsheet import build_snapshot


class TestAppScopes(unittest.TestCase):
    def setUp(self):
        self.bindings = [
            {"modmask": 64, "key": "T", "description": "Open terminal",
             "arg": "HIDDEN_ARGUMENT"},
            {"modmask": 65, "key": "V", "description": "Paste special",
             "arg": "HIDDEN_ARGUMENT"},
        ]
        self.app_rows = [
            {"shortcut": "SHIFT+CTRL+T", "action": "New tab", "category": "Tabs",
             "source": "Ghostty effective keybindings", "kind": "application-live"},
            {"shortcut": "CTRL+C", "action": "Copy", "category": "Clipboard",
             "source": "Ghostty effective keybindings", "kind": "application-live"},
        ]

    def test_focused_supported_app_overrides_desktop(self):
        snapshot = build_snapshot(self.bindings, "com.mitchellh.ghostty", [], {},
                                  live_app_shortcuts=self.app_rows)
        self.assertEqual(snapshot["display_scope"], "application")
        self.assertTrue(all(group["title"].startswith("App · ")
                            for group in snapshot["groups"]))
        actions = str(snapshot["groups"])
        self.assertIn("SHIFT+CTRL+T", actions)
        self.assertNotIn("Open terminal", actions)
        self.assertNotIn("HIDDEN_ARGUMENT", str(snapshot))

    def test_unsupported_app_falls_back_to_live_hyprland(self):
        snapshot = build_snapshot(self.bindings, "zen", [], {},
                                  live_app_shortcuts=[])
        self.assertEqual(snapshot["display_scope"], "desktop")
        self.assertTrue(all(group["title"].startswith("Desktop · ")
                            for group in snapshot["groups"]))
        self.assertIn("Open terminal", str(snapshot["groups"]))

    def test_missing_application_bindings_do_not_become_desktop_commands(self):
        snapshot = build_snapshot(
            self.bindings, "Chatgpt", [], {},
            live_app_shortcuts=[], requested_scope="application",
        )
        self.assertEqual(snapshot["display_scope"], "application")
        self.assertEqual(snapshot["groups"], [])
        self.assertIn("No verified application shortcuts", snapshot["notice"])
        self.assertNotIn("Open terminal", str(snapshot))

    def test_desktop_bindings_require_explicit_desktop_scope(self):
        snapshot = build_snapshot(
            self.bindings, "zen", [], {},
            live_app_shortcuts=self.app_rows, requested_scope="desktop",
        )
        self.assertEqual(snapshot["display_scope"], "desktop")
        self.assertTrue(snapshot["groups"])
        self.assertTrue(all(
            group["title"].startswith("Desktop · ")
            for group in snapshot["groups"]
        ))
        self.assertNotIn("New tab", str(snapshot["groups"]))

    def test_app_shortcuts_still_appear_in_application_scope(self):
        snapshot = build_snapshot(
            self.bindings, "com.mitchellh.ghostty", [], {},
            live_app_shortcuts=self.app_rows, requested_scope="application",
        )
        self.assertEqual(snapshot["display_scope"], "application")
        self.assertEqual(
            {item["shortcut"] for group in snapshot["groups"]
             for item in group["items"]},
            {"SHIFT+CTRL+T", "CTRL+C"},
        )

    def test_overlay_reacts_to_focus_changes_and_extra_modifiers(self):
        qml = (Path(__file__).resolve().parent.parent /
               "keycue/qml/shell.qml").read_text()
        self.assertIn('root.appScope = value.display_scope === "application"', qml)
        self.assertIn('encoded.indexOf("|" + activeLayer + "|")', qml)
        self.assertNotIn("activeExtras.every(", qml)
        self.assertIn("root.matchesCurrentLayer(modelData)", qml)
        self.assertIn('event.name === "activewindow"', qml)
        self.assertIn("refreshPending", qml)
        self.assertIn("Qt.callLater(root.refresh)", qml)
        self.assertNotIn("id: k2Board", qml)
