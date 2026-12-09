"""Curated Hyprland labels are read-only and never provide executable code."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from keycue.cli import main
from keycue.hyprland import resolve_bindings, render_text
from keycue.hyprland_labels import DEFAULT_LABELS, load_labels
from keycue.layers import parse_modifiers


class TestHyprlandLabels(unittest.TestCase):
    def setUp(self):
        self.catalogue = load_labels(DEFAULT_LABELS)

    def test_packaged_catalogue_contains_reviewed_actions(self):
        self.assertEqual(len(self.catalogue.actions), 53)
        self.assertEqual(self.catalogue.actions[(64, 'T')], 'Open terminal (Ghostty)')
        self.assertEqual(self.catalogue.actions[(65, 'V')], 'Open clipboard history')
        self.assertEqual(self.catalogue.actions[(73, '3')],
                         'Move window to workspace 3 and follow')
        self.assertNotIn((65, '0'), self.catalogue.actions)

    def test_exact_modifier_and_key_registration_required(self):
        bindings = [
            {'modmask': 64, 'key': 't', 'description': ''},
            {'modmask': 65, 'key': 'T', 'description': ''},
        ]
        preview = resolve_bindings(bindings, parse_modifiers('SUPER'),
                                   labels=self.catalogue.actions,
                                   label_source=self.catalogue.source)
        self.assertEqual(preview.frame.keys['T'].action, 'Open terminal (Ghostty)')
        self.assertEqual(preview.label_hits, 1)
        shift = resolve_bindings(bindings, parse_modifiers('SUPER+SHIFT'),
                                 labels=self.catalogue.actions)
        self.assertEqual(shift.frame.keys['T'].action,
                         'Hyprland binding (action not described)')
        self.assertEqual(shift.label_hits, 0)

    def test_missing_key_not_added(self):
        preview = resolve_bindings([{'modmask': 64, 'key': 'Q'}],
                                   parse_modifiers('SUPER'), labels=self.catalogue.actions)
        self.assertEqual(set(preview.frame.keys), {'Q'})
        self.assertNotIn('T', preview.frame.keys)

    def test_registered_description_has_priority(self):
        preview = resolve_bindings([{'modmask': 64, 'key': 'T',
                                     'description': 'Updated registered meaning'}],
                                   parse_modifiers('SUPER'), labels=self.catalogue.actions)
        self.assertEqual(preview.frame.keys['T'].action, 'Updated registered meaning')
        self.assertEqual(preview.label_hits, 0)

    def test_ambiguous_bindings_remain_ambiguous(self):
        preview = resolve_bindings([{'modmask': 64, 'key': 't'},
                                    {'modmask': 64, 'key': 'T'}],
                                   parse_modifiers('SUPER'), labels=self.catalogue.actions)
        self.assertEqual(preview.ambiguous_keys, ('T',))
        self.assertIn('ambiguous', preview.frame.keys['T'].action)

    def test_ignored_bindings_not_labeled(self):
        preview = resolve_bindings([{'modmask': 64, 'key': 'T', 'submap': 'resize'},
                                    {'modmask': 64, 'key': 'mouse:272', 'mouse': True}],
                                   parse_modifiers('SUPER'), labels=self.catalogue.actions)
        self.assertEqual(preview.frame.keys, {})
        self.assertEqual(preview.label_hits, 0)

    def test_privacy_json_and_text(self):
        preview = resolve_bindings([{'modmask': 64, 'key': 'T', 'description': '',
                                     'dispatcher': 'secret dispatcher',
                                     'arg': 'PASSWORD_DO_NOT_LOG'}],
                                   parse_modifiers('SUPER'), labels=self.catalogue.actions,
                                   label_source=self.catalogue.source)
        output = render_text(preview) + json.dumps(preview.to_dict())
        self.assertIn('Open terminal (Ghostty)', output)
        self.assertIn('NOT verified live dispatcher actions', output)
        self.assertNotIn('PASSWORD_DO_NOT_LOG', output)
        self.assertNotIn('secret dispatcher', output)

    def test_offline_fixture_does_not_default_to_tensor_labels(self):
        with TemporaryDirectory() as d:
            f = Path(d) / 'snapshot.json'
            f.write_text(json.dumps([{'modmask': 64, 'key': 'T', 'arg': 'HIDDEN'}]))
            with patch('keycue.cli.discover', side_effect=AssertionError('USB!')), \
                 patch('keycue.cli.execute', side_effect=AssertionError('HID!')), \
                 patch('keycue.hyprland.subprocess.run', side_effect=AssertionError('hyprctl!')), \
                 redirect_stdout(StringIO()) as output:
                result = main(['hyprland-preview', '--source', str(f), '--format', 'json'])
            self.assertEqual(result, 0)
            item = json.loads(output.getvalue())
            self.assertEqual(item['keys']['T']['action'],
                             'Hyprland binding (action not described)')
            self.assertIsNone(item['label_source'])

    def test_explicit_labels_in_fixture(self):
        with TemporaryDirectory() as d:
            f = Path(d) / 'snapshot.json'
            f.write_text(json.dumps([{'modmask': 64, 'key': 'T', 'arg': 'SECRET'}]))
            with patch('keycue.hyprland.subprocess.run', side_effect=AssertionError('hyprctl!')), \
                 patch('keycue.cli.execute', side_effect=AssertionError('HID!')), \
                 redirect_stdout(StringIO()) as output:
                result = main(['hyprland-preview', '--source', str(f), '--labels',
                               str(DEFAULT_LABELS), '--format', 'json'])
            self.assertEqual(result, 0)
            item = json.loads(output.getvalue())
            self.assertEqual(item['keys']['T']['action'], 'Open terminal (Ghostty)')
            self.assertEqual(item['labels_used'], 1)
            self.assertNotIn('SECRET', output.getvalue())

    def test_conflicting_cli_flags_refused_before_hyprctl(self):
        with patch('keycue.hyprland.subprocess.run', side_effect=AssertionError('hyprctl!')), \
             redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            result = main(['hyprland-preview', '--labels', str(DEFAULT_LABELS), '--no-labels'])
        self.assertEqual(result, 2)

    def test_invalid_schema_and_alias_duplicates(self):
        examples = [
            'version = 2\nsource = "config"\nbindings = []\n',
            'version = 1\nsource = "config"\nbindings = "bad"\n',
            '''version = 1
source = "config"
[[bindings]]
modifiers = ["SUPER"]
key = "F13"
action = "No such key binding allowed"
''',
            '''version = 1
source = "config"
[[bindings]]
modifiers = ["SUPER"]
key = "LSUPER"
action = "a"
[[bindings]]
modifiers = ["MOD4"]
key = "WIN"
action = "b"
''',
            '''version = 1
source = "config"
[[bindings]]
modifiers = ["SUPER", "MOD4"]
key = "T"
action = "invalid modifier duplication"
''',
        ]
        with TemporaryDirectory() as d:
            f = Path(d) / 'labels.toml'
            for s in examples:
                with self.subTest(s=s):
                    f.write_text(s)
                    with self.assertRaises(ValueError):
                        load_labels(f)

    def test_catalogue_cannot_be_mutated(self):
        with self.assertRaises(TypeError):
            self.catalogue.actions[(64, 'T')] = 'Replaced'


if __name__ == '__main__':
    unittest.main()
