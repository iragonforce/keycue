"""Ensure app shortcuts are not limited to keys on an old K2 diagram."""
import unittest
from pathlib import Path
from keycue.app_discovery import parse_ghostty_keybinds


class TestCompleteAppBindings(unittest.TestCase):
    def test_non_k2_keys_are_visible(self):
        rows = parse_ghostty_keybinds("""
keybind = ctrl+f13=reset_font_size
keybind = ctrl+bracket_left=previous_tab
keybind = alt+page_down=next_tab
keybind = ctrl+kp_1=goto_tab:1
keybind = super+slash=show_inspector
""")
        by_shortcut = {row["shortcut"]: row["action"] for row in rows}
        for key in ("CTRL+F13", "CTRL+BRACKET_LEFT", "ALT+PGDN",
                    "CTRL+KP_1", "SUPER+SLASH"):
            self.assertIn(key, by_shortcut)
        self.assertNotIn("1", str(by_shortcut["CTRL+KP_1"]))

    def test_multi_stroke_bindings_are_preserved(self):
        rows = parse_ghostty_keybinds("""
keybind = ctrl+k>ctrl+c=close_surface
keybind = global:ctrl+shift+f12=toggle_fullscreen
""")
        shortcuts = {row["shortcut"] for row in rows}
        self.assertIn("CTRL+K>CTRL+C", shortcuts)
        self.assertIn("SHIFT+CTRL+F12", shortcuts)

    def test_private_action_parameters_do_not_leak(self):
        rows = parse_ghostty_keybinds("keybind = ctrl+z=text:SECRET_DATA\n")
        self.assertIn("Send text", str(rows))
        self.assertNotIn("SECRET_DATA", str(rows))

    def test_qml_renders_sequences_and_selects_app_context(self):
        qml = (Path(__file__).resolve().parent.parent /
               "keycue/qml/shell.qml").read_text()
        self.assertIn('String(shortcut).split(">")', qml)
        self.assertIn('root.matchesCurrentLayer(modelData)', qml)
        self.assertIn('root.appScope = value.display_scope === "application"', qml)
