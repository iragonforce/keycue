"""System-wide desktop registry tests, entirely offline and no HID."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from keycue.system_registry import (
    _exec_name, audit_running_windows, identify_window, running_window_processes,
    scan_desktop_apps, summary, xdg_application_dirs,
)


def desktop(path: Path, name: str, **values):
    parts = ["[Desktop Entry]", "Type=Application", f"Name={name}"]
    parts.extend(f"{key}={value}" for key, value in values.items())
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")


class TestSystemRegistry(unittest.TestCase):
    def test_systemwide_scan_respects_hidden_and_xdg_precedence(self):
        with TemporaryDirectory() as d:
            base = Path(d)
            user = base / "user"
            system = base / "system"
            user.mkdir()
            system.mkdir()
            desktop(system / "zen.desktop", "System Zen", Exec="zen")
            desktop(user / "zen.desktop", "Custom Zen", Exec="zen")
            desktop(system / "masked.desktop", "Masked", Exec="mask")
            (user / "masked.desktop").write_text(
                "[Desktop Entry]\nType=Application\nHidden=true\n")
            desktop(system / "dolphin.desktop", "Dolphin", Exec="dolphin %u",
                    StartupWMClass="org.kde.dolphin")
            desktop(system / "settings.desktop", "Appearance", Exec="kcmshell6",
                    Categories="Settings;")
            desktop(system / "hidden.desktop", "Invisible", Exec="hidden",
                    NoDisplay="true")
            desktop(system / "other.desktop", "Service", Type="Service")
            registry = scan_desktop_apps([user, system])
            names = {a.desktop_id: a for a in registry}
            self.assertEqual(names["zen.desktop"].name, "Custom Zen")
            self.assertNotIn("masked.desktop", names)
            self.assertNotIn("other.desktop", names)
            self.assertFalse(names["hidden.desktop"].visible)
            self.assertEqual(names["settings.desktop"].category, "settings")
            match = identify_window("org.kde.dolphin", registry)
            self.assertEqual(match["desktop_id"], "dolphin.desktop")
            self.assertEqual(match["basis"], "startup_wm_class")

    def test_avoid_guessing_or_leaking_private_exec_arguments(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            desktop(root / "primary.desktop", "Real App",
                    Exec="/opt/vendor/app --profile /secret/private")
            desktop(root / "second.desktop", "Other",
                    Exec="env FOO=bar /usr/bin/app --private")
            entries = scan_desktop_apps([root])
            result = summary(entries, ["app", "appe"])
            self.assertEqual(result["running"]["matched"], 0)
            self.assertEqual(result["running"]["ambiguous"], 1)
            self.assertEqual(result["running"]["unmatched"], ["appe"])
            self.assertNotIn("/secret/private", json.dumps(result))
            self.assertEqual(identify_window("app", entries)["match"], "ambiguous")

    def test_id_priority_over_executable_collision(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            desktop(root / "zen.desktop", "Zen Browser", Exec="zen")
            desktop(root / "alt.desktop", "Extra Zen Launcher", Exec="zen")
            entries = scan_desktop_apps([root])
            result = identify_window("zen", entries)
            self.assertEqual(result["basis"], "desktop_id")
            self.assertEqual(result["desktop_id"], "zen.desktop")

    def test_unmatched_never_invents_shortcut_coverage(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            desktop(root / "chatgpt.desktop", "ChatGPT",
                    Exec="chatgpt", StartupWMClass="Chatgpt")
            apps = scan_desktop_apps([root])
            report = summary(apps, ["Chatgpt", "unknown"])
            self.assertEqual(report["shortcut_coverage"], "not_measured")
            self.assertEqual(report["running"]["matched"], 1)
            self.assertEqual(report["running"]["unmatched"], ["unknown"])
            self.assertEqual(identify_window("Chatgpt", apps)["name"], "ChatGPT")

    def test_exec_never_executes_or_evaluates_shell(self):
        self.assertEqual(_exec_name("env TEST=1 /usr/bin/zen --new-window"), "zen")
        self.assertEqual(_exec_name("bash -c 'rm -rf /'"), "")
        self.assertEqual(_exec_name("'/usr/bin/FreeCAD' %F"), "freecad")
        self.assertEqual(_exec_name("'malformed"), "")

    def test_running_apps_ignore_private_titles_and_invalid_pids(self):
        fake = [
            {"class": "zen", "pid": 81, "title": "PRIVATE_URL"},
            {"class": "zen", "pid": 82, "title": "SECOND_PRIVATE_URL"},
            {"class": "Ghostty", "pid": 83, "title": "SECRET_TERMINAL"},
            {"class": "Broken", "pid": "invalid"},
        ]
        with patch("keycue.system_registry.subprocess.run",
                   return_value=SimpleNamespace(stdout=json.dumps(fake))):
            actual = running_window_processes()
        self.assertEqual(actual, [("Ghostty", 83), ("zen", 81)])
        self.assertNotIn("PRIVATE", str(actual))

    def test_audit_only_checks_running_apps_with_reported_sources(self):
        class Record:
            def __init__(self, count, sources):
                self.shortcuts = ({},) * count
                self.sources = tuple(sources)

        records = {
            "Ghostty": Record(77, ("native-live",)),
            "zen": Record(0, ()),
        }
        called = []
        def reader(window_class, pid):
            called.append((window_class, pid))
            return records[window_class]
        audit = audit_running_windows(
            [("Ghostty", 101), ("zen", 202), ("unknown", 303)],
            reader=reader, max_windows=2,
        )
        self.assertEqual(called, [("Ghostty", 101), ("zen", 202)])
        self.assertEqual(audit["checked"], 2)
        self.assertEqual(audit["skipped_limit"], 1)
        self.assertEqual(audit["with_reported_shortcuts"], 1)
        self.assertEqual(audit["without_shortcut_source"], ["zen"])
        self.assertEqual(audit["details"][0]["sources"], ["native-live"])
        self.assertEqual(audit["scope"], "running_applications_only")

    def test_xdg_defaults_and_override(self):
        result = xdg_application_dirs(
            home=Path("/home/test"),
            data_home="",
            data_dirs="/usr/local/share:/usr/share",
        )
        self.assertEqual(result[0], Path("/home/test/.local/share/applications"))
        self.assertEqual(result[1], Path("/usr/local/share/applications"))

    def test_malformed_entries_skipped(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            (root / "broken.desktop").write_bytes(b"\xff\xfe")
            desktop(root / "ok.desktop", "Working", Exec="working")
            apps = scan_desktop_apps([root])
            self.assertEqual(len(apps), 1)


if __name__ == "__main__":
    unittest.main()
