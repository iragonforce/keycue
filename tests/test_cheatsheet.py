"""Hardware-free CheatSheet catalogue tests; deliberately no live Hyprland access."""
import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from keycue.cheatsheet import (
    DEFAULT_CATALOGUE, active_window, build_snapshot, category_for_action,
    load_catalogue, main,
)

BINDINGS = [
    {'modmask': 64, 'key': 'T', 'description': '', 'arg': 'PRIVATE_COMMAND'},
    {'modmask': 65, 'key': 'V', 'description': 'Clipboard history', 'arg': 'PRIVATE_COMMAND'},
    {'modmask': 64, 'key': '1', 'description': '', 'arg': 'PRIVATE_COMMAND'},
    {'modmask': 0, 'key': 'F11', 'description': 'Volume down', 'arg': 'PRIVATE_COMMAND'},
    {'modmask': 64, 'key': 'mouse:272', 'mouse': True, 'arg': 'PRIVATE_COMMAND'},
]


class TestCheatSheet(unittest.TestCase):
    def test_builtin_catalogue_is_empty_by_design(self):
        apps = load_catalogue(DEFAULT_CATALOGUE)
        self.assertEqual(len(apps), 3)
        self.assertTrue(all(not app['shortcuts'] for app in apps))

    def test_categorization(self):
        self.assertEqual(category_for_action('Switch workspace 4'), 'Workspaces & displays')
        self.assertEqual(category_for_action('Close focused window'), 'Windows & layout')
        self.assertEqual(category_for_action('Paste'), 'Editing & clipboard')
        self.assertEqual(category_for_action('Open terminal'), 'Applications')

    def test_real_bindings_are_gated(self):
        labels = {(64, 'T'): 'Open terminal', (64, 'V'): 'Fictional unregistered action',
                  (64, '1'): 'Switch workspace 1'}
        result = build_snapshot(BINDINGS, 'com.mitchellh.ghostty',
                                load_catalogue(DEFAULT_CATALOGUE), labels)
        serial = json.dumps(result)
        self.assertIn('Open terminal', serial)
        self.assertIn('Switch workspace 1', serial)
        self.assertNotIn('Fictional unregistered action', serial)
        self.assertNotIn('PRIVATE_COMMAND', serial)
        self.assertTrue(any('SUPER+SHIFT+V' == i['shortcut'] for g in result['groups'] for i in g['items']))

    def test_app_name_tracks_class_but_no_unverified_actions(self):
        catalogue = load_catalogue(DEFAULT_CATALOGUE)
        result = build_snapshot(BINDINGS, 'com.mitchellh.ghostty', catalogue, {})
        self.assertEqual(result['app']['name'], 'Ghostty')
        self.assertEqual(len(result['keyboard']), 6)
        self.assertEqual(
            sum(len(row) for row in result['keyboard']), 84
        )
        self.assertIn('T', result['k2_layers']['SUPER'])
        self.assertNotIn('T', result['k2_layers']['SUPER+CTRL'])
        self.assertFalse(result['app_shortcuts_catalogued'])
        self.assertTrue(all(not g['title'].startswith('App ·') for g in result['groups']))
        unknown = build_snapshot(BINDINGS, 'org.example.NewApp', catalogue, {})
        self.assertEqual(unknown['app']['name'], 'org.example.NewApp')

    def test_app_source_is_explicit(self):
        with TemporaryDirectory() as d:
            file = Path(d) / 'apps.toml'
            file.write_text('''version=1
[[apps]]
name="Ghostty"
classes=["com.mitchellh.ghostty"]
[[apps.shortcuts]]
modifiers=["CTRL","SHIFT"]
key="T"
action="Test action"
category="Tabs"
source="Verified local configuration"
''')
            result = build_snapshot([], 'com.mitchellh.ghostty', load_catalogue(file), {})
            group = result['groups'][0]
            self.assertEqual(group['title'], 'App · Tabs')
            self.assertEqual(group['items'][0]['shortcut'], 'SHIFT+CTRL+T')
            self.assertEqual(group['items'][0]['source'], 'Verified local configuration')

    def test_reject_invalid_or_duplicated_app_classes(self):
        with TemporaryDirectory() as d:
            file = Path(d) / 'bad.toml'
            file.write_text('''version=1
[[apps]]
name="A"
classes=["same"]
shortcuts=[]
[[apps]]
name="B"
classes=["SAME"]
shortcuts=[]
''')
            with self.assertRaises(ValueError):
                load_catalogue(file)
            file.write_text('version=2\napps=[]')
            with self.assertRaises(ValueError):
                load_catalogue(file)

    def test_no_title_leak_from_active_window(self):
        with TemporaryDirectory() as d:
            file = Path(d) / 'window.json'
            file.write_text(json.dumps({'class': 'zen', 'title': 'SECRET PRIVATE URL'}))
            self.assertEqual(active_window(file), 'zen')

    def test_unknown_keys_not_written_to_rgb_hardware(self):
        with TemporaryDirectory() as d:
            file = Path(d) / 'apps.toml'
            file.write_text('''version=1
[[apps]]
name="A"
classes=["a"]
[[apps.shortcuts]]
modifiers=["CTRL"]
key="F18"
action="A"
category="B"
source="C"
''')
            obj = build_snapshot([], 'a', load_catalogue(file), {})
            self.assertIn('CTRL+F18', json.dumps(obj))

    def test_cli_offline_and_no_hid_or_live_queries(self):
        with TemporaryDirectory() as d:
            binds = Path(d) / 'binds.json'
            window = Path(d) / 'window.json'
            binds.write_text(json.dumps(BINDINGS))
            window.write_text(json.dumps({'class': 'zen', 'title': 'PRIVATE_URL'}))
            with patch('keycue.cheatsheet.subprocess.run', side_effect=AssertionError('subprocess called')), \
                 patch('keycue.device.execute', side_effect=AssertionError('HID called')), \
                 redirect_stdout(StringIO()) as out:
                code = main(['snapshot', '--bindings', str(binds), '--window', str(window)])
            self.assertEqual(code, 0)
            result = json.loads(out.getvalue())
            self.assertEqual(result['schema'], 1)
            self.assertEqual(result['app']['name'], 'Zen Browser')
            self.assertNotIn('PRIVATE_URL', out.getvalue())
            self.assertNotIn('PRIVATE_COMMAND', out.getvalue())

    def test_live_modifier_layer_contract(self):
        root = Path(__file__).resolve().parent.parent / "keycue"
        lua = (root / "lua/keycue-events.lua").read_text()
        qml = (root / "qml/shell.qml").read_text()

        for code, modifier in (
            (64, "SUPER"),
            (50, "SHIFT"),
            (37, "CTRL"),
            (133, "ALT"),
        ):
            self.assertIn(f'[{code}] = "{modifier}"', lua)

        self.assertIn('emit("layer:" .. active_layer())', lua)
        self.assertIn('emit("cancel")', lua)
        self.assertIn('emit("up")', lua)
        self.assertIn('eventName.startsWith("keycue:layer:")', qml)
        self.assertIn('activeLayer = "SUPER"', qml)

    def test_light_cheatsheet_modifier_dimming(self):
        qml = (
            Path(__file__).resolve().parent.parent
            / "keycue/qml/shell.qml"
        ).read_text()
        self.assertIn('color: "#FBFBFC"', qml)
        self.assertIn('root.matchesCurrentLayer(modelData)', qml)
        self.assertIn('function matchesCurrentLayer(item)', qml)
        self.assertIn('Behavior on opacity', qml)
        self.assertIn('root.menuColumns', qml)
        self.assertNotIn('id: k2Board', qml)

    def test_content_measured_panel_does_not_clip_shortcut_rows(self):
        qml = (
            Path(__file__).resolve().parent.parent /
            'keycue/qml/shell.qml'
        ).read_text()
        self.assertIn('Math.ceil(menus.implicitHeight)', qml)
        self.assertIn('contentHeight: menus.implicitHeight + 12', qml)
        self.assertIn('screenColumnLimit()', qml)
        self.assertIn('chunkGroups(groups)', qml)
        self.assertIn('anchors { top: false; bottom: false; left: false; right: false }', qml)
        self.assertIn('opacity: scroll.contentHeight > scroll.height + 2 ? 1 : 0', qml)
        self.assertNotIn('implicitHeight: Math.max(230, Math.min(', qml)
        self.assertNotIn('id: k2Board', qml)
        self.assertIn('root.matchesCurrentLayer(modelData)', qml)
        self.assertIn('return source.filter(group => group.items && group.items.length)', qml)

    def test_release_hook_and_panel_constraints_present(self):
        root = Path(__file__).resolve().parent.parent / 'keycue'
        lua = (root / 'lua/keycue-events.lua').read_text()
        qml = (root / 'qml/shell.qml').read_text()
        self.assertIn('input.keyboard.key', lua)
        self.assertIn('emit("up")', lua)
        self.assertIn('emit("cancel")', lua)
        self.assertIn('WlrKeyboardFocus.None', qml)
        self.assertIn('DP-5', qml)
        self.assertNotIn('keycue.device', qml)


if __name__ == '__main__':
    unittest.main()
