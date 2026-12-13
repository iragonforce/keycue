"""Unified discovery and physical-lighting planner contract (hardware-free)."""
import unittest
from unittest.mock import patch

from keycue.discovery_engine import combine_sources, discover_focused
from keycue.dbus_menu import normalize_accelerator, _read_layout
from keycue.lighting_plan import key_from_shortcut, plan_lighting_layers


class TestUnifiedDiscovery(unittest.TestCase):
    def test_dbusmenu_accelerator(self):
        self.assertEqual(normalize_accelerator(["Control", "Shift", "t"]), "SHIFT+CTRL+T")
        self.assertIsNone(normalize_accelerator(["Control"]))

    def test_dbus_menu_tree(self):
        root = (0, {}, [(1, {"label": "_New Tab", "shortcut": [["Control", "t"]]}, [])])
        result = []
        _read_layout(root, result)
        self.assertEqual([(x["shortcut"], x["action"]) for x in result],
                         [("CTRL+T", "New Tab")])

    def test_sources_fall_back_without_inventing_actions(self):
        empty = discover_focused("zen", 123, native_reader=lambda _: [], bus_reader=lambda _: [])
        self.assertEqual(empty.status, "unavailable")
        self.assertEqual(empty.shortcuts, ())
        self.assertIn("Hyprland", empty.note)

    def test_merges_native_and_generic_records(self):
        row = {"shortcut": "CTRL+T", "action": "New Tab", "category": "Tabs"}
        report = combine_sources(("native-live", [row]), ("dbusmenu", [row, {
            "shortcut": "CTRL+N", "action": "New Window"}]))
        self.assertEqual(len(report.shortcuts), 2)
        self.assertEqual(report.sources, ("native-live", "dbusmenu"))
        self.assertEqual(report.shortcuts[0]["source"], "native-live")

    def test_virtual_ghostty_layer_and_no_hid_write(self):
        groups = [{"title": "App · Tabs", "items": [
            {"shortcut": "CTRL+T", "action": "Tab"},
            {"shortcut": "SHIFT+CTRL+T", "action": "Restore tab"},
            {"shortcut": "CTRL+K CTRL+C", "action": "Chord"},
        ]}]
        with patch("keycue.device.execute", side_effect=AssertionError("USB write")):
            plan = plan_lighting_layers(groups, "application")
        self.assertFalse(plan["hardware_write_enabled"])
        from keycue.keymap import KEY_INDICES
        self.assertEqual(len(plan["layers"]["SUPER"]["led_rgb"]), len(KEY_INDICES))
        self.assertIn("T", plan["layers"]["SUPER"]["bright"])
        self.assertIn("T", plan["layers"]["SUPER+CTRL"]["bright"])
        self.assertIn("T", plan["layers"]["SUPER+SHIFT+CTRL"]["bright"])
        self.assertEqual(plan["layers"]["SUPER"]["unmapped_count"], 1)

    def test_desktop_exact_modifier_mapping(self):
        groups = [{"title": "Desktop", "items": [
            {"shortcut": "SUPER+T", "action": "Terminal"},
            {"shortcut": "SUPER+SHIFT+V", "action": "Paste"},
        ]}]
        plan = plan_lighting_layers(groups, "desktop")
        self.assertEqual(plan["layers"]["SUPER"]["bright"], ["T"])
        self.assertEqual(plan["layers"]["SUPER+SHIFT"]["bright"], ["V"])
        self.assertIn("T", plan["layers"]["SUPER+SHIFT"]["dim"])

    def test_k2_key_aliases(self):
        self.assertEqual(key_from_shortcut("CTRL+/"), "SLASH")
        self.assertEqual(key_from_shortcut("CTRL+SPACE"), "SPACE")
        self.assertIsNone(key_from_shortcut("CTRL+F24"))


if __name__ == "__main__":
    unittest.main()
