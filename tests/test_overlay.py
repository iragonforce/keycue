"""Offline Keycue visual preview tests; no HID, compositor or browser required."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from keycue.hyprland_labels import LabelCatalogue
from keycue.overlay import (keyboard_layout, main, render_html, snapshot_payload,
                            write_html)
from keycue.keymap import KEY_INDICES


SAMPLE = [
    {'modmask': 64, 'key': 'T', 'description': '', 'arg': 'PASSWORD_DO_NOT_EMBED',
     'dispatcher': 'SECRET_DISPATCHER'},
    {'modmask': 64, 'key': 'V', 'description': 'Paste', 'arg': 'PRIVATE_ARGUMENT'},
    {'modmask': 65, 'key': 'F', 'description': ''},
    {'modmask': 72, 'key': 'V', 'description': ''},
    {'modmask': 64, 'key': 'mouse:272', 'mouse': True, 'description': 'Drag'},
]


class TestVisualOverlay(unittest.TestCase):
    def test_all_84_keycaps_once(self):
        rows = keyboard_layout()
        keys = [item['key'] for row in rows for item in row]
        self.assertEqual(len(rows), 6)
        self.assertEqual(len(keys), 84)
        self.assertEqual(set(keys), set(KEY_INDICES))
        self.assertTrue(all(item['width'] >= 1 for row in rows for item in row))

    def test_live_snapshot_modes_have_exact_binding_sets(self):
        payload = snapshot_payload(SAMPLE)
        modes = {entry['id']: entry for entry in payload['modes']}
        self.assertEqual(set(modes['SUPER']['keys']), {'T', 'V'})
        self.assertEqual(set(modes['SUPER+SHIFT']['keys']), {'F'})
        self.assertEqual(set(modes['SUPER+ALT']['keys']), {'V'})
        self.assertEqual(modes['SUPER']['count'], 2)
        self.assertNotIn('NONE', modes)  # No registered unmodified keys in fixture.

    def test_curated_labels_only_match_existing_registered_keys(self):
        catalogue = LabelCatalogue('Review, not verified live action', {
            (64, 'T'): 'Open terminal', (64, 'Q'): 'Should not appear',
        })
        modes = {m['id']: m for m in snapshot_payload(SAMPLE, catalogue)['modes']}
        self.assertEqual(modes['SUPER']['keys']['T']['action'], 'Open terminal')
        self.assertEqual(modes['SUPER']['keys']['V']['action'], 'Paste')
        self.assertNotIn('Q', modes['SUPER']['keys'])

    def test_executable_arguments_never_serialized(self):
        output = render_html(snapshot_payload(SAMPLE))
        for secret in ('PASSWORD_DO_NOT_EMBED', 'SECRET_DISPATCHER', 'PRIVATE_ARGUMENT'):
            self.assertNotIn(secret, output)
        self.assertIn('Content-Security-Policy', output)
        self.assertIn("connect-src 'none'", output)

    def test_html_script_escaping_and_dom_safety(self):
        attack = '</script><script>alert("owned")</script>'
        catalogue = LabelCatalogue('test', {(64, 'T'): attack})
        html = render_html(snapshot_payload(SAMPLE, catalogue))
        self.assertNotIn(attack, html)
        self.assertIn(r'\u003c/script\u003e', html)
        self.assertNotIn('innerHTML', html)
        match = re.search(r'const KEYCUE = (\{.*?\});', html)
        self.assertIsNotNone(match)
        decoded = json.loads(match.group(1))
        super_mode = next(m for m in decoded['modes'] if m['id'] == 'SUPER')
        self.assertEqual(super_mode['keys']['T']['action'], attack)

    def test_private_output_and_overwrite_guard(self):
        with TemporaryDirectory() as d:
            target = Path(d) / 'preview.html'
            write_html(target, 'first')
            self.assertEqual(target.read_text(), 'first')
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            with self.assertRaises(FileExistsError):
                write_html(target, 'second')
            self.assertEqual(target.read_text(), 'first')
            write_html(target, 'second', force=True)
            self.assertEqual(target.read_text(), 'second')

    def test_refuse_symlink_even_with_force(self):
        with TemporaryDirectory() as d:
            original = Path(d) / 'original.txt'
            original.write_text('keep me')
            link = Path(d) / 'preview.html'
            link.symlink_to(original)
            with self.assertRaises(ValueError):
                write_html(link, 'unsafe', force=True)
            self.assertEqual(original.read_text(), 'keep me')

    def test_offline_cli_never_calls_hyprctl_or_hid(self):
        with TemporaryDirectory() as d:
            snapshot = Path(d) / 'binds.json'
            snapshot.write_text(json.dumps(SAMPLE))
            outfile = Path(d) / 'preview.html'
            with patch('keycue.hyprland.subprocess.run', side_effect=AssertionError('Called hyprctl')), \
                 patch('keycue.overlay.load_labels', side_effect=AssertionError('Read live labels')), \
                 redirect_stdout(StringIO()) as output:
                code = main(['--source', str(snapshot), '--output', str(outfile)])
            self.assertEqual(code, 0)
            self.assertTrue(outfile.exists())
            self.assertIn('USB/HID writes: 0', output.getvalue())
            self.assertNotIn('PASSWORD_DO_NOT_EMBED', outfile.read_text())

    def test_live_cli_queries_only_once(self):
        with TemporaryDirectory() as d:
            output = Path(d) / 'live.html'
            with patch('keycue.overlay.load_bindings', return_value=SAMPLE) as loader, \
                 patch('keycue.overlay.load_labels', return_value=LabelCatalogue('ops', {(64, 'T'): 'Terminal'})) as labels, \
                 redirect_stdout(StringIO()):
                code = main(['--output', str(output)])
            self.assertEqual(code, 0)
            loader.assert_called_once_with(None)
            labels.assert_called_once()
            self.assertIn('Terminal', output.read_text())

    def test_cli_rejects_conflicting_label_flags_without_system_query(self):
        with patch('keycue.overlay.load_bindings', side_effect=AssertionError('queried system')), \
             redirect_stderr(StringIO()) as errors:
            code = main(['--labels', '/does/not/exist', '--no-labels'])
        self.assertEqual(code, 2)
        self.assertIn('cannot be combined', errors.getvalue())


if __name__ == '__main__':
    unittest.main()
