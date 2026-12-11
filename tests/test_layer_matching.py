"""Hardware-free modifier consistency and snapshot contract tests."""
import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from keycue.cheatsheet import main
from keycue.discovery_engine import DiscoveryReport
from keycue.lighting_plan import (
    key_from_shortcut,
    matching_layers,
    plan_lighting_layers,
)


class TestLayerMatching(unittest.TestCase):
    def test_application_subset_semantics(self):
        self.assertEqual(
            matching_layers("SHIFT+CTRL+T", "application"),
            ("SUPER", "SUPER+SHIFT", "SUPER+CTRL", "SUPER+SHIFT+CTRL"),
        )
        self.assertEqual(
            matching_layers("CTRL+T", "application"),
            ("SUPER", "SUPER+CTRL"),
        )

    def test_desktop_exact_semantics(self):
        self.assertEqual(
            matching_layers("SUPER+SHIFT+T", "desktop"),
            ("SUPER+SHIFT",),
        )
        self.assertEqual(
            matching_layers("CTRL+T", "desktop"),
            (),
        )

    def test_all_eight_modifier_layers(self):
        layers = matching_layers("SHIFT+CTRL+ALT+T", "application")
        self.assertEqual(len(layers), 8)
        self.assertEqual(len(set(layers)), 8)

    def test_multi_stroke_shortcuts_do_not_map_to_one_led(self):
        for shortcut in (
            "CTRL+K>CTRL+C",
            "CTRL+K CTRL+C",
            "CTRL+K>CTRL+SPACE",
        ):
            with self.subTest(shortcut=shortcut):
                self.assertIsNone(key_from_shortcut(shortcut))

    def test_virtual_frames_follow_matching_layers(self):
        groups = [{"title": "App · Tabs", "items": [
            {"shortcut": "SHIFT+CTRL+T", "action": "Restore tab"},
            {"shortcut": "ALT+X", "action": "Other"},
            {"shortcut": "CTRL+K>CTRL+C", "action": "Sequence"},
        ]}]

        plan = plan_lighting_layers(groups, "application")
        self.assertFalse(plan["hardware_write_enabled"])
        self.assertEqual(len(plan["layers"]), 8)

        for layer, frame in plan["layers"].items():
            expected = {
                key_from_shortcut(item["shortcut"])
                for item in groups[0]["items"]
                if layer in matching_layers(item["shortcut"], "application")
                and key_from_shortcut(item["shortcut"]) is not None
            }
            self.assertEqual(set(frame["bright"]), expected)

        self.assertIn("T", plan["layers"]["SUPER+CTRL"]["bright"])
        self.assertIn("T", plan["layers"]["SUPER+SHIFT"]["bright"])
        self.assertNotIn("T", plan["layers"]["SUPER+ALT"]["bright"])

    def test_snapshot_and_qml_share_matching_metadata(self):
        record = {
            "shortcut": "SHIFT+CTRL+T",
            "action": "Restore tab",
            "category": "Tabs",
        }
        report = DiscoveryReport(
            shortcuts=(record,),
            sources=("native-live",),
            status="partial",
            note="Test fixture",
        )

        with TemporaryDirectory() as directory:
            binds = Path(directory) / "binds.json"
            window = Path(directory) / "window.json"
            binds.write_text("[]")
            window.write_text(json.dumps({
                "class": "com.mitchellh.ghostty"
            }))

            output = StringIO()
            with patch(
                "keycue.cheatsheet.discover_focused",
                return_value=report,
            ), redirect_stdout(output):
                code = main([
                    "snapshot",
                    "--bindings", str(binds),
                    "--window", str(window),
                ])

            self.assertEqual(code, 0)
            snapshot = json.loads(output.getvalue())
            item = snapshot["groups"][0]["items"][0]
            self.assertEqual(
                tuple(item["active_layers"]),
                matching_layers(item["shortcut"], "application"),
            )

        qml = Path("keycue/qml/shell.qml").read_text()
        self.assertIn("item.active_layers.includes(activeLayer)", qml)
        self.assertNotIn("activeExtras.every(", qml)


if __name__ == "__main__":
    unittest.main()
