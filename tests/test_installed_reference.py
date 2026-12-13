"""Installed KDE UI references stay advisory; never become virtual LED bindings."""
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from keycue.installed_reference import _xml_actions, installed_kde_references
from keycue.system_registry import DesktopApp


class TestInstalledReferences(unittest.TestCase):
    def setUp(self):
        self.apps = [
            DesktopApp("org.kde.dolphin.desktop", "Dolphin",
                       "org.kde.dolphin", "dolphin", "files", True)
        ]

    def test_parses_only_explicit_ui_declarations_and_labels_unverified(self):
        xml = b"""<gui><Menu name="file"><Action name="new_tab" shortcut="Ctrl+T"/>
        <Action name="open" /><Action name="refresh" shortcut="Ctrl+R"/>
        </Menu></gui>"""
        rows = _xml_actions(xml)
        self.assertEqual([r["shortcut"] for r in rows], ["CTRL+T", "CTRL+R"])
        self.assertTrue(all(r["kind"] == "reference-only" for r in rows))
        self.assertTrue(all(r["confidence"] == "unverified-installed-default"
                            for r in rows))

    def test_reads_only_exactly_identified_packaged_kxmlgui_files(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            folder = root / "kxmlgui6/dolphin"
            folder.mkdir(parents=True)
            (folder / "dolphinui.rc").write_text(
                '<gui><ActionProperties><Action name="find" '
                'shortcut="Ctrl+F"/></ActionProperties></gui>'
            )
            rows = installed_kde_references(
                "org.kde.dolphin", apps=self.apps, data_dirs=[root])
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["shortcut"], "CTRL+F")
            self.assertEqual(
                installed_kde_references("Chatgpt", apps=self.apps,
                                         data_dirs=[root]), [],
            )

    def test_unavailable_or_ambiguous_not_guessed(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            folder = root / "kxmlgui6/dolphin"
            folder.mkdir(parents=True)
            (folder / "dolphinui.rc").write_text(
                '<gui><Action name="find" shortcut="Ctrl+F"/></gui>'
            )
            dup = DesktopApp("dolphin2.desktop", "Other",
                             "org.kde.dolphin", "dolphin", "files", True)
            self.assertEqual(
                installed_kde_references("org.kde.dolphin",
                    apps=self.apps + [dup], data_dirs=[root]), [],
            )
            self.assertEqual(installed_kde_references(
                "missing", apps=self.apps, data_dirs=[root]), [])

    def test_rejects_symlinks_and_entity_injection(self):
        payload = (
            b'<!DOCTYPE gui [ <!ENTITY leaked SYSTEM "file:///etc/passwd"> ]>'
            b'<gui><Action name="leak" shortcut="Ctrl+L"/></gui>'
        )
        self.assertEqual(_xml_actions(payload), [])
        with TemporaryDirectory() as d:
            root = Path(d)
            folder = root / "kxmlgui6/dolphin"
            folder.mkdir(parents=True)
            target = root / "outside"
            target.write_text('<gui><Action name="evil" shortcut="Ctrl+E"/></gui>')
            (folder / "dolphinui.rc").symlink_to(target)
            self.assertEqual(installed_kde_references(
                "org.kde.dolphin", apps=self.apps, data_dirs=[root]), [])

    def test_reference_audit_keeps_active_coverage_unchanged(self):
        from keycue.system_registry import main
        with (
            patch("keycue.system_registry.scan_desktop_apps", return_value=self.apps),
            patch("keycue.system_registry.running_window_processes",
                  return_value=[("org.kde.dolphin", 123)]),
            patch("keycue.system_registry.audit_running_windows",
                  return_value={"with_reported_shortcuts": 0, "details": []}),
            patch("keycue.installed_reference.installed_kde_references",
                  return_value=[{"shortcut": "CTRL+F"}]),
            redirect_stdout(StringIO()) as output,
        ):
            self.assertEqual(main(["--running", "--audit", "--references"]), 0)
        report = json.loads(output.getvalue())
        self.assertEqual(
            report["running_shortcut_audit"]["with_reported_shortcuts"], 0)
        self.assertEqual(
            report["installed_references"]["records"][0]["reference_count"], 1)
        self.assertTrue(report["installed_references"]["not_active_shortcut_coverage"])

    def test_rejects_non_modifiable_fabrication(self):
        xml = b'<gui><Action name="no_shortcut"/><Action shortcut="Ctrl+N"/></gui>'
        self.assertEqual(_xml_actions(xml), [])


if __name__ == "__main__":
    unittest.main()
