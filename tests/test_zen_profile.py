"""Read-only Zen profile adapter contracts; uses only temporary test files."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from keycue.zen_profile import (
    _label, _profile_dir, _shortcut, discover_zen_shortcuts,
    parse_installed_key_markup,
)
from keycue.discovery_engine import discover_focused


SAMPLE = """<keyset>
 <key id="key_newNavigatorTab" key="T" modifiers="accel" command="cmd_newNavigatorTab"/>
 <key id="zen-copy-url" key="U" modifiers="alt" command="cmd_zenCopyCurrentURL"/>
 <key id="key_close" key="W" modifiers="accel" command="cmd_close"/>
 <key id="unbound" command="cmd_noBinding"/>
 <key id="disabled" key="X" modifiers="ctrl" command="cmd_disabled" disabled="true"/>
 <key id="private" key="L" modifiers="alt" command="cmd_private" oncommand="openSecret('/home/u')"/>
</keyset>"""


class TestZenProfile(unittest.TestCase):
    def test_markup_parser_only_key_elements_with_actions(self):
        result = parse_installed_key_markup(SAMPLE)
        self.assertIn("key_newNavigatorTab", result)
        self.assertIn("zen-copy-url", result)
        self.assertEqual(result["key_newNavigatorTab"]["key"], "T")

    def test_linux_accel_is_ctrl_not_super(self):
        self.assertEqual(_shortcut({"key": "t", "modifiers": "accel"}), "CTRL+T")
        self.assertEqual(_shortcut({"key": "T", "modifiers": "meta,shift"}), "SUPER+SHIFT+T")
        self.assertEqual(_shortcut({"keycode": "VK_PAGE_DOWN", "modifiers": "control"}), "CTRL+PGDN")
        self.assertIsNone(_shortcut({"key": "T", "modifiers": "unknown"}))

    def test_label_uses_command_identifier_not_executed_body(self):
        self.assertEqual(_label("cmd_zenCopyCurrentURL"), "Zen copy current url")
        self.assertNotIn("openSecret", _label("cmd_private"))

    def _fixture(self, directory):
        root = Path(directory)
        base = root / ".zen"
        base.mkdir()
        profile = base / "default-profile"
        profile.mkdir()
        (base / "profiles.ini").write_text(
            "[InstallHASH]\nDefault=default-profile\n"
            "[Profile0]\nName=Default\nIsRelative=1\nPath=default-profile\nDefault=1\n"
        )
        app = root / "zen"
        app.mkdir()
        with zipfile.ZipFile(app / "omni.ja", "w") as bundle:
            bundle.writestr("chrome/browser/content/browser/browser.xhtml", SAMPLE)
        return base, profile, app

    def test_merge_saved_overrides_and_removed_binding(self):
        with TemporaryDirectory() as d:
            base, profile, app = self._fixture(d)
            (profile / "customKeys.json").write_text(json.dumps({
                "zen-copy-url": {"key": "C", "modifiers": "accel,shift"},
                "key_close": {},
                "missing-id": {"key": "Z", "modifiers": "alt"},
            }))
            rows = discover_zen_shortcuts(base=base, package_roots=(app,))
            by_action = {row["action"]: row for row in rows}
            self.assertEqual(by_action["New navigator tab"]["shortcut"], "CTRL+T")
            self.assertEqual(by_action["Zen copy current url"]["shortcut"], "SHIFT+CTRL+C")
            self.assertNotIn("Close", by_action)
            self.assertNotIn("Missing id", by_action)
            self.assertFalse(any(row["shortcut"] == "ALT+Z" for row in rows))
            self.assertTrue(all(row["kind"] == "application-installed-configuration" for row in rows))
            self.assertFalse(any("openSecret" in str(row) for row in rows))

    def test_no_installed_package_returns_no_guesses(self):
        with TemporaryDirectory() as d:
            base, profile, _app = self._fixture(d)
            (profile / "customKeys.json").write_text(
                json.dumps({"key_newNavigatorTab": {"modifiers": "accel", "key": "T"}})
            )
            self.assertEqual(discover_zen_shortcuts(base=base, package_roots=()), [])

    def test_ambiguous_profile_not_treated_as_active(self):
        with TemporaryDirectory() as d:
            base, profile, app = self._fixture(d)
            (base / "profiles.ini").write_text(
                "[InstallA]\nDefault=default-profile\n[InstallB]\nDefault=elsewhere\n"
            )
            (profile / "customKeys.json").write_text(json.dumps({
                "key_newNavigatorTab": {"key": "Z", "modifiers": "alt"}
            }))
            rows = discover_zen_shortcuts(base=base, package_roots=(app,))
            self.assertEqual(
                next(row["shortcut"] for row in rows if row["action"] == "New navigator tab"),
                "CTRL+T",
            )
            self.assertTrue(all(row["source"] == "Zen installed key definitions" for row in rows))

    def test_discovery_does_not_claim_native_live_for_zen(self):
        report = discover_focused(
            "zen", 42, native_reader=lambda _class: [
                {"shortcut": "CTRL+T", "action": "New tab",
                 "source": "Zen installed key definitions"}
            ], bus_reader=lambda _pid: [],
        )
        self.assertEqual(report.sources, ("installed-config",))
        self.assertEqual(report.shortcuts[0]["source"], "Zen installed key definitions")
        self.assertEqual(report.status, "partial")


if __name__ == "__main__":
    unittest.main()
