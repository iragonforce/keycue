"""Generic KDE user-defined shortcut discovery tests (no GUI, no HID)."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from keycue.discovery_engine import discover_focused
from keycue.kde_config import (
    discover_kde_shortcuts, parse_kconfig_shortcuts, parse_kxmlgui_override,
)
from keycue.system_registry import DesktopApp


class TestKdeConfiguredShortcuts(unittest.TestCase):
    def setUp(self):
        self.app = DesktopApp(
            desktop_id="org.kde.dolphin.desktop",
            name="Dolphin", startup_wm_class="org.kde.dolphin",
            executable="dolphin", category="files", visible=True,
        )

    def test_action_properties_only_without_menu_or_private_paths(self):
        xml = b"""<?xml version="1.0"?>
<gui name="dolphin" version="2">
  <Menu name="file"><Action name="not_configured" shortcut="Ctrl+P"/></Menu>
  <ActionProperties>
    <Action name="show_hidden_files" shortcut="Ctrl+Shift+H"/>
    <Action name="new_window" shortcut="Meta+N"/>
    <Action name="disabled_action" shortcut="none"/>
    <Action name="/private/history" shortcut="Ctrl+J"/>
  </ActionProperties>
</gui>"""
        rows = parse_kxmlgui_override(xml)
        self.assertEqual(
            [(r["shortcut"], r["action"]) for r in rows],
            [("SHIFT+CTRL+H", "show hidden files"), ("SUPER+N", "new window")],
        )
        self.assertEqual(rows[0]["confidence"], "configured-not-runtime-verified")
        self.assertEqual(rows[0]["kind"], "application-configured")
        self.assertNotIn("PRIVATE", str(rows))

    def test_standard_kconfig_shortcuts_and_disabled_entries(self):
        rows = parse_kconfig_shortcuts("""[General]
token=SECRET
[Shortcuts]
copy=Ctrl+C
alternate=Ctrl+Alt+F8;Meta+K
missing=none
path/PRIVATE=Ctrl+Q
sequence=Ctrl+K, Ctrl+C
""")
        self.assertEqual(
            {r["shortcut"] for r in rows},
            {"CTRL+C", "CTRL+ALT+F8", "SUPER+K", "CTRL+K>CTRL+C"},
        )
        self.assertNotIn("SECRET", str(rows))
        self.assertNotIn("PRIVATE", str(rows))

    def test_scans_kf5_kf6_for_one_exact_app(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            for version, key in (("kxmlgui5", "Ctrl+R"), ("kxmlgui6", "Ctrl+Shift+J")):
                directory = root / "data" / version / "dolphin"
                directory.mkdir(parents=True)
                (directory / "dolphinui.rc").write_text(
                    '<gui><ActionProperties><Action name="refresh" '
                    f'shortcut="{key}"/></ActionProperties></gui>')
            cfg = root / "config"
            cfg.mkdir()
            (cfg / "dolphinrc").write_text("[Shortcuts]\nfind=Ctrl+F\n")
            rows = discover_kde_shortcuts(
                "org.kde.dolphin", applications=[self.app],
                data_home=root / "data", config_home=cfg,
            )
            self.assertEqual(
                {r["shortcut"] for r in rows},
                {"CTRL+R", "SHIFT+CTRL+J", "CTRL+F"},
            )
            self.assertTrue(all(r["source"].startswith("KDE user") for r in rows))

    def test_no_records_for_wrong_or_ambiguous_app(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            data = root / "kxmlgui6" / "dolphin"
            data.mkdir(parents=True)
            (data / "dolphinui.rc").write_text(
                '<gui><ActionProperties><Action name="test" '
                'shortcut="Ctrl+P"/></ActionProperties></gui>')
            self.assertEqual(discover_kde_shortcuts(
                "Chatgpt", applications=[self.app], data_home=root), [])
            ambiguous = DesktopApp(
                "dolphin-alt.desktop", "Alt", "org.kde.dolphin", "dolphin",
                "files", True,
            )
            self.assertEqual(discover_kde_shortcuts(
                "org.kde.dolphin", applications=[self.app, ambiguous],
                data_home=root), [])

    def test_no_symlinks_or_xml_entity_expansion(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            directory = root / "kxmlgui6" / "dolphin"
            directory.mkdir(parents=True)
            outside = root / "outside"
            outside.write_text('<gui><ActionProperties><Action name="test" '
                               'shortcut="Ctrl+P"/></ActionProperties></gui>')
            (directory / "dolphinui.rc").symlink_to(outside)
            self.assertEqual(discover_kde_shortcuts(
                "org.kde.dolphin", applications=[self.app],
                data_home=root), [])
            self.assertEqual(parse_kxmlgui_override(
                b'<!DOCTYPE gui [ <!ENTITY x SYSTEM "file:///secret"> ]>'
                b'<gui><ActionProperties><Action name="test" shortcut="Ctrl+P" />'
                b'</ActionProperties></gui>'), [])

    def test_generic_discovery_includes_explicit_kde_config(self):
        configured = [{
            "shortcut": "CTRL+F", "action": "find",
            "category": "Configured actions", "kind": "application-configured",
            "confidence": "configured-not-runtime-verified",
        }]
        with patch("keycue.discovery_engine.discover_kde_shortcuts",
                   return_value=configured):
            report = discover_focused(
                "org.kde.dolphin", 0,
                native_reader=lambda window_class: [],
            )
        self.assertEqual(report.sources, ("kde-config",))
        self.assertEqual(report.shortcuts[0]["shortcut"], "CTRL+F")
        self.assertEqual(report.shortcuts[0]["confidence"],
                         "configured-not-runtime-verified")


if __name__ == "__main__":
    unittest.main()
