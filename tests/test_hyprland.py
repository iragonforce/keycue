"""Read-only Hyprland adapter tests. No actual hyprctl or HID access."""
import json
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from keycue.cli import main
from keycue.hyprland import load_bindings, modifier_mask, resolve_bindings, render_text
from keycue.layers import parse_modifiers

SAMPLE = [
    {'modmask': 64, 'key': 'space', 'submap': '', 'description': '', 'dispatcher': 'HL.Dispatcher(exec)',
     'arg': 'SECRET_DO_NOT_ECHO'},
    {'modmask': 64, 'key': 'T', 'submap': '', 'description': 'Open terminal', 'arg': 'SECRET_DO_NOT_ECHO'},
    {'modmask': 64, 'key': 'k', 'submap': '', 'description': ''},
    {'modmask': 65, 'key': 'F', 'submap': '', 'description': 'Fullscreen'},
    {'modmask': 65, 'key': 'V', 'submap': '', 'description': ''},
    {'modmask': 72, 'key': 'V', 'submap': '', 'description': 'Floating toggle'},
    {'modmask': 73, 'key': 'left', 'submap': '', 'description': 'Move window'},
    {'modmask': 64, 'key': 'mouse:272', 'mouse': True, 'submap': '', 'description': 'Drag'},
    {'modmask': 64, 'key': 'T', 'submap': 'resize', 'description': 'Resize submap action'},
    {'modmask': 0, 'key': 'F1', 'submap': ''},
]

class TestHyprland(unittest.TestCase):
    def test_mask_bit_mapping(self):
        for text, mask in [('SUPER', 64), ('SUPER+SHIFT', 65), ('SUPER+ALT', 72),
                           ('SUPER+SHIFT+ALT', 73), ('CTRL', 4), ('none', 0)]:
            with self.subTest(text=text):
                self.assertEqual(modifier_mask(parse_modifiers(text)), mask)

    def test_exact_modifiers_and_colors(self):
        super_frame = resolve_bindings(SAMPLE, parse_modifiers('SUPER'))
        self.assertEqual(set(super_frame.frame.keys), {'SPACE', 'T', 'K'})
        self.assertEqual(super_frame.frame.keys['SPACE'].hex_colour, '#FFFFFF')
        self.assertEqual(super_frame.frame.keys['SPACE'].action,
                         'Hyprland binding (action not described)')
        self.assertEqual(super_frame.frame.keys['T'].action, 'Open terminal')
        shift = resolve_bindings(SAMPLE, parse_modifiers('SUPER+SHIFT'))
        self.assertEqual(set(shift.frame.keys), {'F','V'})
        self.assertEqual(shift.frame.keys['F'].hex_colour, '#0088FF')
        self.assertEqual(set(resolve_bindings(SAMPLE, parse_modifiers('SUPER+ALT')).frame.keys), {'V'})
        self.assertEqual(set(resolve_bindings(SAMPLE, parse_modifiers('SUPER+SHIFT+ALT')).frame.keys), {'LEFT'})

    def test_default_submap_and_mouse_skipped(self):
        r = resolve_bindings(SAMPLE, parse_modifiers('SUPER'))
        self.assertEqual(r.total, len(SAMPLE))
        self.assertEqual(r.exact_modifier_matches, 5)
        self.assertEqual(r.skipped, {'mouse_binding': 1, 'other_submap': 1})
        self.assertNotIn('SECRET_DO_NOT_ECHO', render_text(r))
        self.assertNotIn('Resize submap action', render_text(r))
        self.assertNotIn('HL.Dispatcher', render_text(r))

    def test_unsupported_names_and_masks_filtered(self):
        input_ = SAMPLE + [
            {'modmask': 64, 'key': 'kp_1', 'submap': ''},
            {'modmask': 64, 'key': '', 'keycode': 23, 'submap': ''},
            {'modmask': 80, 'key': 'X', 'submap': ''},  # Mod2 bit not supported
            {'modmask': '64', 'key': 'A', 'submap': ''},
            {'modmask': True, 'key': 'A', 'submap': ''},
        ]
        r = resolve_bindings(input_, parse_modifiers('SUPER'))
        self.assertEqual(r.skipped['key_not_on_k2'], 1)
        self.assertEqual(r.skipped['missing_key_name'], 1)
        self.assertEqual(r.skipped['unsupported_modifier_mask'], 3)
        self.assertNotIn('X', r.frame.keys)

    def test_collision_marked_not_silently_overwritten(self):
        r = resolve_bindings([
            {'modmask': 64, 'key': 'v', 'description': 'One'},
            {'modmask': 64, 'key': 'V', 'description': 'Two'},
        ], parse_modifiers('SUPER'))
        self.assertEqual(r.ambiguous_keys, ('V',))
        self.assertEqual(r.frame.keys['V'].action, '2 registered bindings (ambiguous)')
        self.assertEqual(r.to_dict()['ambiguous_keys'], ['V'])

    def test_release_and_universal_submap(self):
        r = resolve_bindings([
            {'modmask': 64, 'key': 'Q', 'release': True},
            {'modmask': 64, 'key': 'W', 'submap': 'resize', 'submap_universal': True,
             'description': 'Universal action'},
        ], parse_modifiers('SUPER'))
        self.assertTrue(r.frame.keys['Q'].action.endswith('[on release]'))
        self.assertEqual(r.frame.keys['W'].action, 'Universal action')

    def test_json_structure_for_overlay(self):
        r = resolve_bindings(SAMPLE, parse_modifiers('SUPER+SHIFT'))
        j = r.to_dict()
        self.assertEqual(j['mode'], 'hyprland-virtual-preview')
        self.assertEqual(j['source'], 'registered-hyprland-bindings')
        self.assertEqual(j['modifier_mask'], 65)
        self.assertEqual(j['keys']['V']['packet_position'], 70)
        self.assertEqual(j['off_keys'], 82)
        self.assertNotIn('arg', json.dumps(j))
        self.assertNotIn('SECRET_DO_NOT_ECHO', json.dumps(j))

    def test_file_load_has_no_hyprctl(self):
        with TemporaryDirectory() as d:
            file = Path(d)/'binds.json'
            file.write_text(json.dumps(SAMPLE))
            with patch('keycue.hyprland.subprocess.run', side_effect=AssertionError('hyprctl invoked')):
                self.assertEqual(load_bindings(file), SAMPLE)

    def test_live_load_uses_fixed_command_and_timeout(self):
        with patch('keycue.hyprland.subprocess.run',
                   return_value=subprocess.CompletedProcess(['hyprctl'], 0, json.dumps(SAMPLE), '')) as run:
            self.assertEqual(load_bindings(), SAMPLE)
        run.assert_called_once_with(['hyprctl', '-j', 'binds'], capture_output=True,
                                    text=True, check=True, timeout=8)

    def test_invalid_data_fails_closed(self):
        with TemporaryDirectory() as d:
            f = Path(d)/'bad.json'
            for data in ('not json', '{}', '[1, 2]'):
                with self.subTest(data=data):
                    f.write_text(data)
                    with self.assertRaises(ValueError):
                        load_bindings(f)
        with self.assertRaises(ValueError):
            modifier_mask(frozenset({'FN'}))

    def test_cli_offline_safe_and_json(self):
        with TemporaryDirectory() as d:
            f = Path(d)/'snapshot.json'
            f.write_text(json.dumps(SAMPLE))
            with patch('keycue.cli.discover', side_effect=AssertionError('USB discovery invoked')), \
                 patch('keycue.cli.execute', side_effect=AssertionError('HID write invoked')), \
                 patch('keycue.hyprland.subprocess.run', side_effect=AssertionError('hyprctl invoked')), \
                 redirect_stdout(StringIO()) as stdout:
                code = main(['hyprland-preview','--source',str(f),
                             '--modifiers','SUPER+SHIFT','--format','json'])
            self.assertEqual(code, 0)
            j = json.loads(stdout.getvalue())
            self.assertEqual(set(j['keys']), {'F','V'})
            self.assertNotIn('SECRET_DO_NOT_ECHO', stdout.getvalue())

    def test_cli_invalid_modifiers_do_not_query_hyprland(self):
        with patch('keycue.hyprland.subprocess.run', side_effect=AssertionError('hyprctl invoked')), \
             patch('keycue.cli.discover', side_effect=AssertionError('USB discovery invoked')), \
             redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.assertEqual(main(['hyprland-preview','--modifiers','SUPER+FN']), 2)

if __name__ == '__main__':
    unittest.main()
