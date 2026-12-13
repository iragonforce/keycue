"""Opt-in, read-only application shortcut export contract (no GUI/HID)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from keycue.discovery_engine import discover_focused
from keycue.runtime_export import (
    MAX_BYTES, discover_runtime_shortcuts, parse_export, process_start_ticks,
)


class TestRuntimeExport(unittest.TestCase):
    def setUp(self):
        self.pid = os.getpid()
        self.ticks = process_start_ticks(self.pid)
        self.assertIsInstance(self.ticks, int)
        self.app = "Chatgpt"
        self.payload = {
            "schema": 1,
            "pid": self.pid,
            "process_start_ticks": self.ticks,
            "window_class": self.app,
            "shortcuts": [
                {"shortcut": "Ctrl+N", "action": "New chat", "category": "Chats"},
                {"shortcut": "super+shift+t", "action": "Open sidebar"},
            ],
        }

    def test_parser_preserves_actual_exported_bindings(self):
        rows = parse_export(self.payload, pid=self.pid, window_class=self.app,
                            start_ticks=self.ticks)
        self.assertEqual([x["shortcut"] for x in rows],
                         ["CTRL+N", "SUPER+SHIFT+T"])
        self.assertEqual(rows[0]["action"], "New chat")
        self.assertTrue(all(x["kind"] == "application-exported" for x in rows))

    def test_rejects_wrong_app_recycled_pid_or_schema(self):
        for change in (
            {"schema": 2},
            {"schema": True},
            {"pid": self.pid + 1},
            {"process_start_ticks": self.ticks + 1},
            {"window_class": "zen"},
        ):
            payload = {**self.payload, **change}
            self.assertEqual(
                parse_export(payload, pid=self.pid, window_class=self.app,
                             start_ticks=self.ticks),
                [], change,
            )

    def test_rejects_invalid_key_name_text_and_duplicates(self):
        payload = {**self.payload, "shortcuts": [
            {"shortcut": "CTRL+N", "action": "New chat"},
            {"shortcut": "CTRL+N", "action": "New chat"},
            {"shortcut": "CTRL+Q", "action": "Private\ntext"},
            {"shortcut": "CTRL+ALT+WHAT?", "action": "Invalid key"},
            {"shortcut": "CTRL+W", "action": "Window", "category": "\x00"},
        ]}
        rows = parse_export(payload, pid=self.pid, window_class=self.app,
                            start_ticks=self.ticks)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["shortcut"], "CTRL+N")

    def test_private_file_read_and_no_missing_publisher_guess(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            folder = root / "keycue/exports"
            folder.mkdir(parents=True, mode=0o700)
            folder.chmod(0o700)
            location = folder / f"{self.pid}.json"
            self.assertEqual(
                discover_runtime_shortcuts(self.pid, self.app, runtime_dir=root),
                [],
            )
            location.write_text(json.dumps(self.payload))
            location.chmod(0o600)
            rows = discover_runtime_shortcuts(self.pid, self.app, runtime_dir=root)
            self.assertEqual(len(rows), 2)
            location.chmod(0o644)
            self.assertEqual(discover_runtime_shortcuts(
                self.pid, self.app, runtime_dir=root), [])
            location.chmod(0o600)
            folder.chmod(0o755)
            self.assertEqual(discover_runtime_shortcuts(
                self.pid, self.app, runtime_dir=root), [])

    def test_rejects_symlink_and_excessive_content(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            folder = root / "keycue/exports"
            folder.mkdir(parents=True)
            folder.chmod(0o700)
            target = root / "target"
            target.write_text(json.dumps(self.payload))
            target.chmod(0o600)
            location = folder / f"{self.pid}.json"
            location.symlink_to(target)
            self.assertEqual(discover_runtime_shortcuts(
                self.pid, self.app, runtime_dir=root), [])
            location.unlink()
            location.write_bytes(b" " * (MAX_BYTES + 1))
            location.chmod(0o600)
            self.assertEqual(discover_runtime_shortcuts(
                self.pid, self.app, runtime_dir=root), [])

    def test_focus_discovery_consumes_cooperative_output(self):
        expected = [{"shortcut": "CTRL+N", "action": "New chat",
                     "category": "Chats", "kind": "application-exported"}]
        report = discover_focused(
            "Chatgpt", self.pid,
            native_reader=lambda window_class: [],
            bus_reader=lambda pid: [],
            runtime_reader=lambda pid, window_class: expected
            if (pid, window_class) == (self.pid, "Chatgpt") else [],
        )
        self.assertEqual(len(report.shortcuts), 1)
        self.assertEqual(report.sources, ("runtime-export",))
        self.assertEqual(report.shortcuts[0]["action"], "New chat")


if __name__ == "__main__":
    unittest.main()
