"""System registry identity enrichment must not fabricate shortcuts."""
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import unittest

from keycue.cheatsheet import main
from keycue.discovery_engine import DiscoveryReport
from keycue.system_registry import DesktopApp


class TestRegistrySnapshot(unittest.TestCase):
    def _snapshot(self, apps):
        with patch("keycue.cheatsheet.load_bindings", return_value=[]), \
             patch("keycue.cheatsheet.active_window", return_value="org.kde.dolphin"), \
             patch("keycue.cheatsheet.load_catalogue", return_value=[]), \
             patch("keycue.cheatsheet.load_labels",
                   return_value=SimpleNamespace(actions={}, source="")), \
             patch("keycue.cheatsheet.discover_focused",
                   return_value=DiscoveryReport((), (), "unavailable", "No source")), \
             patch("keycue.cheatsheet.scan_desktop_apps", return_value=apps), \
             patch("keycue.cheatsheet.subprocess.run",
                   return_value=SimpleNamespace(stdout='{"pid":321}')), \
             redirect_stdout(StringIO()) as out:
            self.assertEqual(main(["snapshot"]), 0)
        return json.loads(out.getvalue())

    def test_known_desktop_identity_is_not_shortcut_provenance(self):
        row = DesktopApp("org.kde.dolphin.desktop", "Dolphin",
                         "org.kde.dolphin", "dolphin", "files", True)
        snapshot = self._snapshot([row])
        self.assertEqual(snapshot["app"]["desktop_id"], row.desktop_id)
        self.assertEqual(snapshot["app"]["name"], "Dolphin")
        self.assertEqual(snapshot["app"]["identity_basis"], "startup_wm_class")
        self.assertEqual(snapshot["discovery"]["count"], 0)
        self.assertEqual(snapshot["groups"], [])
        self.assertFalse(snapshot["lighting"]["hardware_write_enabled"])

    def test_ambiguous_apps_do_not_masquerade_as_confirmed(self):
        rows = [DesktopApp(f"dolphin-{i}.desktop", f"Dolphin {i}",
                           "org.kde.dolphin", "dolphin", "files", True)
                for i in range(2)]
        snapshot = self._snapshot(rows)
        self.assertNotIn("desktop_id", snapshot["app"])
        self.assertEqual(snapshot["app"]["name"], "org.kde.dolphin")
        self.assertEqual(snapshot["groups"], [])


if __name__ == "__main__":
    unittest.main()
